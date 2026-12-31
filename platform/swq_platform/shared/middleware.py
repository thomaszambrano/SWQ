"""Dos guardas que tienen que correr antes que el endpoint: el tope del cuerpo y el
registro de acceso.

Los dos son ASGI puro, por lo mismo que el identificador de petición: `BaseHTTPMiddleware`
corre el resto de la aplicación en otra tarea, y eso rompe los `ContextVar` y convierte
cualquier excepción en una que llega envuelta.
"""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING

from .errores import problema

if TYPE_CHECKING:  # pragma: no cover
    from starlette.types import ASGIApp, Message, Receive, Scope, Send

log = logging.getLogger(__name__)


class TopeDeCuerpo:
    """Rechaza un cuerpo más grande que el tope, antes de leerlo entero.

    Dos comprobaciones y las dos hacen falta. El `Content-Length` atrapa al cliente honesto
    con un lote enorme y le ahorra subirlo. Contar lo que de verdad llega atrapa al otro:
    una petición con `Transfer-Encoding: chunked` no declara longitud, y sin esta segunda
    cuenta el tope sería una sugerencia.

    Rechaza con 413 y no cortando la conexión: el equipo tiene que poder distinguir «tu
    lote es demasiado grande, mándalo partido» de «se cayó la red», porque la respuesta a
    cada una es distinta y sólo una de las dos se arregla reintentando igual.

    Esto existe y no se usa el `max_body_size` que trae FastAPI porque el nativo contesta
    `text/plain` cuando la longitud viene declarada y `{"detail": ...}` cuando el cuerpo
    llega en trozos: dos formas, ninguna `problem+json` (ADR 026). Su valor por defecto es
    `None` —sin tope—, así que no hay dos guardas compitiendo.
    """

    def __init__(self, app: ASGIApp, maximo: int) -> None:
        self.app = app
        self.maximo = maximo

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        if (declarado := _longitud_declarada(scope)) is not None and declarado > self.maximo:
            await self._rechazar(scope, receive, send, declarado)
            return

        recibidos = 0
        excedido = False

        async def contar() -> Message:
            nonlocal recibidos, excedido
            mensaje = await receive()
            if mensaje["type"] == "http.request":
                recibidos += len(mensaje.get("body", b""))
                if recibidos > self.maximo:
                    excedido = True
                    # Cortar el cuerpo acá es lo que detiene la lectura. Lo que la
                    # aplicación haga a partir de este punto —levantar por desconexión,
                    # devolver un 400 por JSON truncado— se descarta: la respuesta de esta
                    # petición ya está decidida y es el 413.
                    return {"type": "http.disconnect"}
            return mensaje

        async def enviar(mensaje: Message) -> None:
            if not excedido:
                await send(mensaje)

        try:
            await self.app(scope, contar, enviar)
        except Exception:
            if not excedido:
                raise
        if excedido:
            await self._rechazar(scope, receive, send, recibidos)

    async def _rechazar(self, scope: Scope, receive: Receive, send: Send, bytes_: int) -> None:
        respuesta = problema(
            413,
            "cuerpo-demasiado-grande",
            "El cuerpo es demasiado grande",
            f"el tope es {self.maximo} bytes y llegaron {bytes_}",
            maximo_bytes=self.maximo,
        )
        await respuesta(scope, receive, send)


class RegistroDeAcceso:
    """Una línea por petición, con el identificador puesto por el middleware de afuera.

    Reemplaza el log de acceso de uvicorn, que no sabe del identificador. Lo que se
    registra es método, ruta **del patrón** y estado — nunca la query string: ahí es donde
    viaja lo que alguien filtra sin querer.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        empezo = time.perf_counter()
        estado = 500

        async def observar(mensaje: Message) -> None:
            nonlocal estado
            if mensaje["type"] == "http.response.start":
                estado = int(mensaje["status"])
            await send(mensaje)

        try:
            await self.app(scope, receive, observar)
        finally:
            log.info(
                "%s %s %s",
                scope.get("method", "?"),
                _ruta(scope),
                estado,
                extra={
                    "metodo": scope.get("method", "?"),
                    "ruta": _ruta(scope),
                    "estado": estado,
                    "ms": round((time.perf_counter() - empezo) * 1000, 1),
                },
            )


def _ruta(scope: Scope) -> str:
    """El patrón de la ruta si Starlette ya lo resolvió —`/v1/eventos/{id}` y no
    `/v1/eventos/9f3…`—, porque agrupar por ruta sólo sirve si no lleva el identificador
    adentro."""
    if (ruta := scope.get("route")) is not None and (patron := getattr(ruta, "path", None)):
        return str(patron)
    return str(scope.get("path", "?"))


def _longitud_declarada(scope: Scope) -> int | None:
    for nombre, valor in scope.get("headers", []):
        if nombre.lower() == b"content-length":
            try:
                return int(valor)
            except ValueError:
                return None
    return None
