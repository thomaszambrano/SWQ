"""Cómo se ve un error desde afuera. Una sola forma, para todos los servicios.

El cuerpo es `application/problem+json` (RFC 9457): `type`, `title`, `status`, `detail`, y
los campos propios que haga falta. No es por purismo — es que **el que lee estos errores es
un Android en una cabina, no una persona.** El equipo tiene que decidir, sin intervención,
entre tres cosas que se parecen: reintentar más tarde, descartar el lote porque está mal
armado, o dejar de hablar porque lo revocaron. Con `{"error": "algo falló"}` esa decisión
se toma comparando cadenas de texto, y el día que alguien corrija una tilde el equipo
cambia de comportamiento. Con un `type` estable, no.

Tres reglas que el formato no da gratis:

- **El `request_id` va en todos los cuerpos de error.** Es el único campo que sirve igual
  en los dos lados: el equipo lo guarda en su log, y con él se encuentra en el servidor la
  línea completa que no se publicó.
- **La entrada del cliente no se refleja.** Un error de validación de Pydantic trae el
  valor que falló en `input`, y devolverlo es eco: lo que entró vuelve a salir, y el que lo
  mandó no era necesariamente el que lo va a leer. Se devuelve dónde falló y por qué, nunca
  qué venía ahí.
- **Una excepción inesperada no cuenta nada en producción.** El texto de un error de
  SQLAlchemy trae el SQL y a veces los valores. Afuera va `status: 500` y el
  `request_id`; el detalle queda en el registro, que es donde tiene que estar.

Las tres están en el ADR 026, junto con la razón por la que el `type` es un URN y no una URL
y por la que un slug publicado no se vuelve a renombrar.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from .configuracion import Configuracion
from .peticion import actual

if TYPE_CHECKING:  # pragma: no cover
    from starlette.types import ASGIApp, Receive, Scope, Send

log = logging.getLogger(__name__)

TIPO_DE_CONTENIDO = "application/problem+json"

PREFIJO_DE_TIPO = "urn:swq:error:"
"""Un URN y no una URL. Una URL promete una página que explica el error, y una promesa de
documentación que nadie va a escribir se convierte en un 404 dentro de un mensaje de error.
El URN identifica sin prometer, que es lo único que el equipo necesita para comparar."""


class ErrorDeServicio(Exception):
    """Un error que el servicio decidió devolver, con su forma ya resuelta.

    Que tenga `tipo` es lo que lo separa de un `HTTPException`: el `tipo` es la parte
    estable, la que el equipo compara; el `titulo` y el `detalle` son para el humano que
    está leyendo, y pueden cambiar de redacción sin romper a nadie.
    """

    estado: int = 500
    tipo: str = "error-interno"
    titulo: str = "Error interno"

    def __init__(self, detalle: str | None = None, **extra: Any) -> None:
        super().__init__(detalle or self.titulo)
        self.detalle = detalle
        self.extra = extra


def problema(
    estado: int,
    tipo: str,
    titulo: str,
    detalle: str | None = None,
    **extra: Any,
) -> JSONResponse:
    """El cuerpo del error, con el identificador de la petición siempre puesto."""
    cuerpo: dict[str, Any] = {
        "type": f"{PREFIJO_DE_TIPO}{tipo}",
        "title": titulo,
        "status": estado,
        "request_id": actual().id,
    }
    if detalle is not None:
        cuerpo["detail"] = detalle
    cuerpo.update(extra)
    return JSONResponse(cuerpo, status_code=estado, media_type=TIPO_DE_CONTENIDO)


class LimiteDeError:
    """La red que recoge lo que nadie esperaba, **dentro** del identificador de petición.

    Existe por un detalle de cómo arma Starlette su pila: el manejador que uno registra
    para `Exception` no corre en un manejador de ruta, corre en `ServerErrorMiddleware`,
    que es la capa más externa de todas — más externa que cualquier middleware que uno
    agregue. Y ahí afuera el `ContextVar` del identificador ya se restableció, así que el
    500 salía sin `request_id` y sin la cabecera: justo el error que más falta hace poder
    rastrear, y el único que salía sin con qué.

    Esta capa va por dentro, donde el identificador todavía existe. El manejador de
    `ServerErrorMiddleware` sigue registrado y sigue sirviendo, para lo que reviente en los
    middlewares que están por fuera de ésta.
    """

    def __init__(self, app: ASGIApp, config: Configuracion) -> None:
        self.app = app
        self.config = config

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            await self.app(scope, receive, send)
        except Exception as error:
            log.exception(
                "error no manejado",
                extra={"ruta": scope.get("path", "?"), "metodo": scope.get("method", "?")},
            )
            respuesta = problema(
                500,
                "error-interno",
                "Error interno",
                str(error) if self.config.revela_el_detalle_del_error else None,
            )
            await respuesta(scope, receive, send)


def registrar_manejadores(app: FastAPI, config: Configuracion) -> None:
    """Deja los cuatro manejadores puestos. Son cuatro y no uno porque las causas son
    distintas y el equipo tiene que poder distinguirlas."""

    async def de_servicio(_: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, ErrorDeServicio)
        return problema(error.estado, error.tipo, error.titulo, error.detalle, **error.extra)

    async def de_http(_: Request, error: Exception) -> JSONResponse:
        """Los que levanta Starlette sola: 404, 405, 401 de una dependencia.

        Se convierten a la misma forma para que el equipo no tenga que parsear dos
        formatos según qué capa haya fallado.
        """
        assert isinstance(error, HTTPException)
        detalle = error.detail if isinstance(error.detail, str) else None
        return problema(
            error.status_code,
            _TIPOS_HTTP.get(error.status_code, "error-http"),
            _TITULOS_HTTP.get(error.status_code, "Petición rechazada"),
            detalle,
        )

    async def de_validacion(_: Request, error: Exception) -> JSONResponse:
        assert isinstance(error, RequestValidationError)
        return problema(
            422,
            "cuerpo-invalido",
            "El cuerpo de la petición no tiene la forma esperada",
            "Un tipo conocido con datos inválidos se rechaza; no se guarda a medias.",
            errores=_sin_la_entrada(error.errors()),
        )

    async def inesperado(peticion: Request, error: Exception) -> JSONResponse:
        log.exception(
            "error no manejado",
            extra={"ruta": peticion.url.path, "metodo": peticion.method},
        )
        return problema(
            500,
            "error-interno",
            "Error interno",
            str(error) if config.revela_el_detalle_del_error else None,
        )

    app.add_exception_handler(ErrorDeServicio, de_servicio)
    app.add_exception_handler(HTTPException, de_http)
    app.add_exception_handler(RequestValidationError, de_validacion)
    app.add_exception_handler(Exception, inesperado)


def _sin_la_entrada(errores: Sequence[Any]) -> list[dict[str, Any]]:
    """Dónde falló y por qué, nunca qué venía ahí.

    `loc` es la ruta al campo —`["body", 3, "payload", "kind"]`— y eso es lo que el que
    escribió el firmware necesita para encontrarlo. `input` y `ctx` son el valor que
    falló, y ésos no vuelven.
    """
    return [
        {
            "loc": [str(parte) for parte in falla.get("loc", ())],
            "type": falla.get("type", ""),
            "msg": falla.get("msg", ""),
        }
        for falla in errores
    ]


_TIPOS_HTTP = {
    401: "sin-credencial",
    403: "prohibido",
    404: "no-existe",
    405: "metodo-no-permitido",
    413: "cuerpo-demasiado-grande",
    429: "demasiadas-peticiones",
    503: "no-disponible",
}

_TITULOS_HTTP = {
    401: "Falta la credencial o no sirve",
    403: "La credencial no alcanza para esto",
    404: "No existe",
    405: "Método no permitido",
    413: "El cuerpo es demasiado grande",
    429: "Demasiadas peticiones",
    503: "No disponible",
}
