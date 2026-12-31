"""La aplicación de `ops-api`, armada con la fábrica de `shared/`."""

from __future__ import annotations

from fastapi import APIRouter, FastAPI
from sqlalchemy import Engine

from ..shared.app import crear_app
from ..shared.configuracion import Configuracion, desde_el_entorno
from . import casos, identidad, indicadores, transiciones
from .identidad import Operador

SERVICIO = "ops-api"

DESCRIPCION = """\
Lo que ve y hace la central: la cola de casos abiertos, el detalle de cada uno con su
evidencia y su auditoría, y las seis cosas que se le pueden hacer a un caso —tomarlo, soltarlo,
acusarlo, resolverlo, cerrarlo, anotarlo—. No escribe evidencia —la consola no tiene `insert`
sobre `events` (ADR 012 y 024)— y la cola se ordena por severidad y se pagina por llave, no por
desplazamiento (ADR 032).

Las transiciones no las escribe este servicio: las escriben seis funciones de la base, y la
consola no tiene `update` sobre `cases` (ADR 035). Un caso no se puede cerrar sin motivo porque
a `closed` sólo se llega desde `resolved`, y no queda asignado a dos personas porque asignar
compara contra el dueño que vio la pantalla.

Y los indicadores: incidentes por 1.000 km monitoreados, tiempo de respuesta y tasa de
confirmación, agrupados por flota, conductor o equipo. La tasa no viaja nunca sin su
cobertura, y vale `null` —no cero— cuando no hubo kilómetros que dividir (ADR 016 y 036).

Primero `POST /v1/sesion`, que es el único endpoint sin autenticar y cambia la contraseña del
operador por una sesión de doce horas. Después, todo lo demás con esa sesión en
`Authorization: Bearer` (ADR 034). Quién hizo qué sale de la sesión y nunca del cuerpo.
"""


def rutas() -> APIRouter:
    """Los endpoints del servicio.

    La dependencia de sesión va sobre los enrutadores y no endpoint por endpoint, y esa es
    la diferencia entre una regla y una costumbre: el que escribió el endpoint de «tomar el
    caso» no tuvo que acordarse de exigir la sesión, porque no hay forma de colgarlo acá sin
    ella. Sólo `identidad` queda afuera, porque es la puerta: pedir sesión para pedir sesión
    no deja entrar a nadie.
    """
    enrutador = APIRouter(prefix="/v1")
    enrutador.include_router(identidad.rutas())
    enrutador.include_router(casos.rutas(), dependencies=[Operador])
    enrutador.include_router(transiciones.rutas(), dependencies=[Operador])
    enrutador.include_router(indicadores.rutas(), dependencies=[Operador])
    return enrutador


def crear(config: Configuracion | None = None, motor: Engine | None = None) -> FastAPI:
    """Arma la aplicación.

    Hasta el ADR 034 esta función se negaba a armarla en producción, porque no había
    autenticación y una consola abierta en producción es la flota entera —conductores,
    placas y rutas— para quien encuentre el puerto (ADR 033). Ya hay puerta, así que la
    guarda se fue: lo que la reemplaza no es una promesa en un README sino la dependencia
    de `rutas()` y la prueba que recorre la aplicación endpoint por endpoint exigiéndola.
    """
    configuracion = config if config is not None else desde_el_entorno(SERVICIO)
    return crear_app(
        servicio=SERVICIO,
        titulo="SWQ · ops-api",
        descripcion=DESCRIPCION,
        rutas=rutas(),
        config=configuracion,
        motor=motor,
    )
