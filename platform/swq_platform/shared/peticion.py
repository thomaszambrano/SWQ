"""El identificador de petición: el hilo que une una línea del registro con un error que
alguien está mirando en la consola.

Tres decisiones, y la primera es la que importa.

**El identificador lo genera el servidor, siempre.** Lo intuitivo es tomar el
`X-Request-Id` que mande el cliente, y eso funciona entre servicios de uno mismo. Acá el
cliente es un equipo en una cabina, con firmware que se actualiza tarde y mal: un equipo
que mande el mismo identificador en cada petición —porque alguien lo dejó fijo en una
constante— vuelve inútil el registro justo cuando hay que investigarlo. Y un identificador
que viene de afuera entra sin más a las líneas del registro, que es como se inyecta una
línea falsa en un log que alguien va a leer. Así que el servidor acuña el suyo.

**Lo que el cliente mandó no se tira: se guarda aparte**, en `cliente`, y sólo si tiene
forma inocua. Sirve para cruzar el registro del servidor con el del equipo cuando el equipo
los guarda, y no puede hacer daño porque nunca es la llave de nada.

**Viaja en un `ContextVar` y no en un argumento.** Quien escribe en el registro —una
función de tres niveles de profundidad, un manejador de errores de Starlette— no recibe el
`Request`, y hacérselo llegar a mano obligaría a enhebrarlo por toda la pila para un dato
que es del ambiente y no del cálculo.
"""

from __future__ import annotations

import re
from contextvars import ContextVar
from dataclasses import dataclass
from secrets import token_hex
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

CABECERA = "x-request-id"

FORMA_ACEPTABLE = re.compile(r"^[A-Za-z0-9._:-]{1,64}$")
"""Lo que se acepta repetir del cliente: letras, dígitos y cuatro signos, hasta 64. Sin
espacios ni saltos de línea, que es lo que haría falta para partir una línea del registro
en dos y escribir la segunda."""


@dataclass(frozen=True, slots=True)
class Peticion:
    """Lo que identifica a una petición en el registro."""

    id: str
    cliente: str | None = None
    """El `X-Request-Id` que mandó el equipo, si tenía forma aceptable. Nunca es la llave
    de nada: es una pista para cruzar dos registros."""


_SIN_PETICION = Peticion(id="-")

_ACTUAL: ContextVar[Peticion] = ContextVar("peticion", default=_SIN_PETICION)


def actual() -> Peticion:
    """La petición en curso, o una vacía si no hay ninguna (un worker, un script)."""
    return _ACTUAL.get()


def nuevo_id() -> str:
    """32 hexadecimales de `secrets`. Opaco a propósito: un contador diría cuántas
    peticiones recibe el servicio, y eso no tiene por qué viajar en una cabecera."""
    return token_hex(16)


class IdentificadorDePeticion:
    """Middleware ASGI puro: acuña el identificador y lo devuelve en la respuesta.

    ASGI puro y no `BaseHTTPMiddleware` porque aquél envuelve la aplicación en una tarea
    aparte, y un `ContextVar` puesto en la tarea de afuera no siempre es el que ve el
    endpoint. El valor tiene que estar visible en el mismo contexto donde corre el
    manejador, que es donde se escribe el registro.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        peticion = Peticion(id=nuevo_id(), cliente=_del_cliente(scope))
        testigo = _ACTUAL.set(peticion)
        try:

            async def enviar(mensaje: Message) -> None:
                if mensaje["type"] == "http.response.start":
                    cabeceras = list(mensaje.get("headers", []))
                    cabeceras.append((CABECERA.encode("latin-1"), peticion.id.encode("latin-1")))
                    mensaje["headers"] = cabeceras
                await send(mensaje)

            await self.app(scope, receive, enviar)
        finally:
            _ACTUAL.reset(testigo)


def _del_cliente(scope: Scope) -> str | None:
    esperada = CABECERA.encode("latin-1")
    for nombre, valor in scope.get("headers", []):
        if nombre.lower() != esperada:
            continue
        try:
            texto = valor.decode("latin-1")
        except UnicodeDecodeError:  # pragma: no cover - latin-1 decodifica cualquier byte
            return None
        return texto if FORMA_ACEPTABLE.match(texto) else None
    return None
