"""La aplicación de `ingest-api`, armada con la fábrica de `shared/`."""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from sqlalchemy import Engine

from ..shared.app import crear_app
from ..shared.configuracion import Configuracion

SERVICIO = "ingest-api"

DESCRIPCION = """\
Recibe lo que producen los equipos de cabina. La identidad es del equipo y sale de su
credencial, nunca del cuerpo de la petición (ADR 005). La entrega es *al menos una vez*:
el mismo evento puede llegar diez veces y se guarda una, por su `event_id` (UUIDv7), que
el equipo pone y es la llave de idempotencia.
"""


def rutas() -> APIRouter:
    """Los endpoints del servicio."""
    return APIRouter(prefix="/v1", tags=["ingesta"])


def crear(config: Configuracion | None = None, motor: Engine | None = None) -> FastAPI:
    return crear_app(
        servicio=SERVICIO,
        titulo="SWQ · ingest-api",
        descripcion=DESCRIPCION,
        rutas=rutas(),
        config=config,
        motor=motor,
    )
