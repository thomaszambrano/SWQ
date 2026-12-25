"""La aplicación de `ops-api`, armada con la fábrica de `shared/`."""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from sqlalchemy import Engine

from ..shared.app import crear_app
from ..shared.configuracion import Configuracion, desde_el_entorno
from . import casos

SERVICIO = "ops-api"

DESCRIPCION = """\
Lo que ve la central: la cola de casos abiertos y el detalle de cada uno con su evidencia y
su auditoría. No escribe evidencia —la consola no tiene `insert` sobre `events` (ADR 012 y 024)—
y la cola se ordena por severidad y se pagina por llave, no por desplazamiento (ADR 032).

**Sin autenticación todavía** (fase 4 del plan). Fuera de producción eso no cuesta nada;
en producción la aplicación se niega a arrancar (ADR 033).
"""


class ConsolaSinAutenticacion(RuntimeError):
    """`ops-api` en producción sin autenticación: la fábrica no arma la aplicación.

    Falla al arrancar y no en la primera petición a propósito. Un servicio que arranca y
    sirve es un servicio que alguien pone detrás de un dominio, y el día que alguien
    descubra que no pedía credenciales van a ser los eventos de la flota entera —con
    nombres de conductores, placas y rutas— los que llevaban meses expuestos. Un proceso
    que no levanta se nota en el primer despliegue, que es cuando cuesta barato.

    Se quita en una línea el día que `shared/auth.py` exista. Mientras tanto, lo honesto es
    que el servicio diga por qué no arranca en vez de fingir que está terminado.
    """

    def __init__(self) -> None:
        super().__init__(
            f"{SERVICIO} no arranca en producción: todavía no hay autenticación de "
            "usuarios (fase 4, `shared/auth.py`), y una consola abierta en producción "
            "expone la flota entera. Ver el ADR 033."
        )


def rutas() -> APIRouter:
    """Los endpoints del servicio. Hoy son los dos de lectura de la cola.

    Las transiciones del caso —tomar, reconocer, cerrar con motivo— no están todavía, y no
    es por falta de ganas: cada una escribe una fila de auditoría con un actor, y hoy no
    hay de dónde sacar el actor. Una auditoría con el actor inventado es peor que no tener
    auditoría, porque parece que responde la pregunta.
    """
    enrutador = APIRouter(prefix="/v1", tags=["casos"])
    enrutador.include_router(casos.rutas())
    return enrutador


def crear(config: Configuracion | None = None, motor: Engine | None = None) -> FastAPI:
    configuracion = config if config is not None else desde_el_entorno(SERVICIO)
    if configuracion.entorno.es_produccion:
        raise ConsolaSinAutenticacion
    return crear_app(
        servicio=SERVICIO,
        titulo="SWQ · ops-api",
        descripcion=DESCRIPCION,
        rutas=rutas(),
        config=configuracion,
        motor=motor,
    )
