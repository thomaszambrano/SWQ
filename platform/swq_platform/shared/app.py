"""La fábrica: de acá salen `ingest-api` y `ops-api`, con las mismas guardas puestas.

Una fábrica y no un `app = FastAPI()` a nivel de módulo, por la misma razón por la que la
configuración es perezosa: un módulo que al importarse crea la aplicación necesita el
entorno completo para importarse, y entonces no hay forma de levantar dos aplicaciones
distintas en un proceso de pruebas ni de inyectarle un motor de mentira a una.

Lo que la fábrica garantiza, y por eso ningún servicio lo repite:

1. **El identificador de petición es lo más externo.** Si no lo fuera, un error en otra
   guarda se registraría sin él, que es justo el error que uno quiere encontrar.
2. **El tope del cuerpo corre antes del endpoint**, no adentro.
3. **Los errores salen en una sola forma** (`problem+json`, `errores.py`).
4. **Hay dos endpoints de salud y hacen cosas distintas** — ver abajo, que es donde más
   fácil se mete un error caro.

Los endpoints se escriben con `def` y no con `async def` a propósito: SQLAlchemy acá es
síncrono, y una función síncrona la corre FastAPI en un hilo del pool, que es lo correcto.
Un `async def` que adentro hace una consulta bloqueante bloquea el bucle de eventos entero
—todas las peticiones, no sólo la suya— y el síntoma es una latencia que sube bajo carga
sin que ninguna consulta se vea lenta. Está en el ADR 025.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Request
from sqlalchemy import Connection, Engine, text

from . import registro
from .basedatos import conexion_de, crear_motor
from .configuracion import Configuracion, desde_el_entorno
from .errores import ErrorDeServicio, LimiteDeError, registrar_manejadores
from .middleware import RegistroDeAcceso, TopeDeCuerpo
from .peticion import IdentificadorDePeticion

log = logging.getLogger(__name__)


class BaseNoDisponible(ErrorDeServicio):
    """La base no contesta. 503 y no 500: el 503 le dice al equipo «vuelve a intentar»,
    y el 500 le dice «algo está roto, no insistas». Reintentar es lo correcto acá."""

    estado = 503
    tipo = "base-no-disponible"
    titulo = "La base de datos no está disponible"


def conexion(peticion: Request) -> Iterator[Connection]:
    """La dependencia que inyecta la conexión del motor de **esta** aplicación.

    Sale de `app.state` y no de un global: así una prueba le pasa su propio motor a la
    fábrica y no hay nada que parchar.
    """
    yield from conexion_de(peticion.app.state.motor)


Conexion = Depends(conexion)


def crear_app(
    *,
    servicio: str,
    titulo: str,
    descripcion: str,
    rutas: APIRouter,
    config: Configuracion | None = None,
    motor: Engine | None = None,
) -> FastAPI:
    """Arma la aplicación de un servicio.

    `motor` existe para las pruebas: con uno dado, la aplicación no crea ni desecha nada y
    el dueño del motor es quien lo pasó. Sin él, lo crea al arrancar con el DSN del
    entorno y lo desecha al parar.
    """
    configuracion = config if config is not None else desde_el_entorno(servicio)
    registro.configurar(configuracion)

    @asynccontextmanager
    async def ciclo(app: FastAPI) -> AsyncIterator[None]:
        propio = motor is None
        app.state.motor = crear_motor() if propio else motor
        app.state.config = configuracion
        log.info(
            "%s arriba",
            servicio,
            extra={"entorno": str(configuracion.entorno), "motor_propio": propio},
        )
        try:
            yield
        finally:
            if propio:
                app.state.motor.dispose()
            log.info("%s abajo", servicio)

    sin_publicar: dict[str, Any] = (
        {}
        if configuracion.publica_documentacion
        else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    )
    app = FastAPI(
        title=titulo,
        description=descripcion,
        version=configuracion.version,
        lifespan=ciclo,
        **sin_publicar,
    )

    # El último que se agrega es el más externo, así que esto se lee de abajo hacia
    # arriba: identificador, registro de acceso, red de errores, tope del cuerpo, rutas.
    # El identificador va de último para que las otras tres ya lo lleven puesto, y la red
    # de errores va por dentro de él porque un 500 sin identificador es el error que no se
    # puede rastrear.
    app.add_middleware(TopeDeCuerpo, maximo=configuracion.maximo_de_bytes_por_peticion)
    app.add_middleware(LimiteDeError, config=configuracion)
    app.add_middleware(RegistroDeAcceso)
    app.add_middleware(IdentificadorDePeticion)

    registrar_manejadores(app, configuracion)
    app.include_router(_salud(servicio, configuracion))
    app.include_router(rutas)
    return app


def _salud(servicio: str, config: Configuracion) -> APIRouter:
    """Los dos endpoints de salud, que **no son el mismo con otro nombre**.

    `/salud` responde sin tocar la base. Es el que mira el orquestador para decidir si
    **matar y reiniciar** el proceso, y si dependiera de la base, una caída de Postgres de
    treinta segundos reiniciaría todas las réplicas de todos los servicios a la vez — y
    entonces cuando la base vuelva, lo que la recibe es una estampida de arranques en
    frío. Una base caída no se arregla reiniciando lo que la consulta.

    `/listo` sí la consulta. Es el que mira el balanceador para decidir si **mandarle
    tráfico**, y ahí la respuesta correcta sí es «a mí no, todavía no puedo trabajar».
    """
    rutas = APIRouter(tags=["salud"])

    @rutas.get("/salud", summary="Vivo (no toca la base)")
    def salud() -> dict[str, str]:
        return {"estado": "vivo", "servicio": servicio, "version": config.version}

    @rutas.get("/listo", summary="Listo para recibir tráfico (consulta la base)")
    def listo(peticion: Request) -> dict[str, str]:
        try:
            with peticion.app.state.motor.connect() as abierta:
                abierta.execute(text("select 1"))
        except Exception as error:
            log.warning("la base no contesta", extra={"causa": type(error).__name__})
            raise BaseNoDisponible(
                "la base no contestó al `select 1` de la comprobación"
            ) from error
        return {"estado": "listo", "servicio": servicio, "version": config.version}

    return rutas
