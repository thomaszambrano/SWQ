"""Un Postgres de verdad para estas pruebas, y una base propia para cada una.

No hay SQLite acá y no es por gusto: buena parte del esquema son cosas que SQLite no tiene
—columnas generadas, particiones por rango, permisos por columna, `jsonb`—, así que una
prueba contra SQLite diría que todo está bien sobre un esquema que no es el que se
despliega.

De dónde sale el Postgres, en orden:

1. `SWQ_DATABASE_SUPERUSER_URL` o `SWQ_DATABASE_URL` si están en el entorno, que es lo que
   hace CI con el servicio de Postgres del workflow;
2. si no, un clúster efímero levantado con `initdb` y apagado al terminar la sesión.

Si no hay ninguna de las dos, **estas pruebas fallan en vez de saltarse.** Un `skip` en un
log verde no se distingue de un `pass`: el día que el servicio de Postgres de CI no
arranque, nadie se enteraría de que el esquema dejó de probarse.

La base migrada se arma una sola vez y cada prueba trabaja sobre una copia hecha con
`create database ... template ...`, que cuesta milisegundos. Copiar no es un lujo: varias
de estas pruebas rompen cosas a propósito —insertan duplicados, intentan `update` sobre
`events`, revocan permisos—, y sobre una base compartida el orden de ejecución cambiaría el
resultado.
"""

from collections.abc import Iterator

import pytest
from sqlalchemy import Connection, Engine, create_engine, text

from swq_platform.db.dsn import con_base, para_sqlalchemy
from swq_platform.db.migrar import subir
from swq_platform.postgres import cluster_efimero, dsn_del_entorno

PLANTILLA = "swq_plantilla"


def _nombre(nodo: str, prefijo: str) -> str:
    """Un nombre de base estable por prueba y válido como identificador de Postgres."""
    return f"swq_{prefijo}{abs(hash(nodo)) % 10**12:012d}"


def _crear(administracion: str, nombre: str, plantilla: str | None = None) -> None:
    motor = create_engine(para_sqlalchemy(administracion), isolation_level="AUTOCOMMIT")
    with motor.connect() as conexion:
        _borrar_en(conexion, nombre)
        molde = f" template {plantilla}" if plantilla else ""
        conexion.execute(text(f"create database {nombre}{molde}"))
    motor.dispose()


def _borrar(administracion: str, nombre: str) -> None:
    motor = create_engine(para_sqlalchemy(administracion), isolation_level="AUTOCOMMIT")
    with motor.connect() as conexion:
        _borrar_en(conexion, nombre)
    motor.dispose()


def _borrar_en(conexion: Connection, nombre: str) -> None:
    # Una conexión olvidada impide el `drop`, y también impide usar la base como molde.
    conexion.execute(
        text(
            "select pg_terminate_backend(pid) from pg_stat_activity "
            "where datname = :n and pid <> pg_backend_pid()"
        ),
        {"n": nombre},
    )
    conexion.execute(text(f"drop database if exists {nombre}"))


@pytest.fixture(scope="session")
def administracion() -> Iterator[str]:
    """Un DSN con derecho a crear bases y roles: del entorno, o de un clúster efímero."""
    if (delentorno := dsn_del_entorno()) is not None:
        yield con_base(delentorno, "postgres")
        return
    with cluster_efimero() as cluster:
        yield cluster.dsn


@pytest.fixture(scope="session")
def plantilla(administracion: str) -> Iterator[str]:
    """Una base migrada hasta `head`, que sirve de molde para las demás."""
    _crear(administracion, PLANTILLA)
    destino = con_base(administracion, PLANTILLA)
    motor = create_engine(para_sqlalchemy(destino))
    with motor.begin() as conexion:
        subir(conexion)
    motor.dispose()
    yield destino
    _borrar(administracion, PLANTILLA)


@pytest.fixture
def dsn(administracion: str, plantilla: str, request: pytest.FixtureRequest) -> Iterator[str]:
    """Una base propia para la prueba, copiada de la plantilla ya migrada."""
    nombre = _nombre(request.node.nodeid, "p")
    _crear(administracion, nombre, plantilla=PLANTILLA)
    yield con_base(plantilla, nombre)
    _borrar(administracion, nombre)


@pytest.fixture
def motor(dsn: str) -> Iterator[Engine]:
    creado = create_engine(para_sqlalchemy(dsn))
    yield creado
    creado.dispose()


@pytest.fixture
def vacia(administracion: str, request: pytest.FixtureRequest) -> Iterator[Engine]:
    """Una base sin migrar, para las pruebas que corren las migraciones ellas mismas."""
    nombre = _nombre(request.node.nodeid, "v")
    _crear(administracion, nombre)
    creado = create_engine(para_sqlalchemy(con_base(administracion, nombre)))
    yield creado
    creado.dispose()
    _borrar(administracion, nombre)
