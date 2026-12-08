"""El motor de SQLAlchemy y la conexión que recibe cada petición.

**Un motor por aplicación, creado al arrancar y desechado al parar.** No un global: un
global se crea en el import, y entonces importar el módulo ya exige un DSN —la misma
trampa que `db/dsn.py` evita— y dos aplicaciones en un mismo proceso de pruebas comparten
un pool que ninguna de las dos cierra.

**`pool_pre_ping` activo.** Una conexión del pool puede estar muerta sin que el proceso lo
sepa: el Postgres administrado se reinicia en su ventana de mantenimiento, un balanceador
corta lo que lleva cinco minutos quieto. Sin el ping, la primera petición después de eso
falla con un error de conexión que parece un incidente y es una conexión rancia. El ping
cuesta un viaje de ida y vuelta por conexión tomada del pool.

**Cada petición abre una transacción y la cierra.** La ingesta de un lote tiene que ser
todo o nada: un lote a medias deja huecos de `seq` que son indistinguibles de una pérdida
de red, y entonces la única señal de pérdida que tiene el sistema empieza a dar falsos
positivos. Quien quiera escribir fuera de la transacción de la petición que abra la suya;
no hay forma accidental de hacerlo.
"""

from __future__ import annotations

from collections.abc import Iterator

from sqlalchemy import Connection, Engine, create_engine

from ..db.dsn import dsn as dsn_del_entorno
from ..db.dsn import para_sqlalchemy

TAMANO_DEL_POOL = 5
DESBORDE_DEL_POOL = 5
"""Cinco y cinco por proceso. Deliberadamente chico: el límite de conexiones de un Postgres
administrado se reparte entre todas las réplicas de todos los servicios, y un pool generoso
por proceso es cómo se agota ese límite el día que el autoescalado hace su trabajo."""

RECICLAR_A_LOS = 1800
"""Media hora. Por debajo del tiempo que un balanceador deja quieta una conexión ociosa."""


def crear_motor(dsn: str | None = None) -> Engine:
    """El motor del servicio. Sin argumento, el DSN sale del entorno — y si no está, falla
    diciendo cuál falta, que es mejor que fallar en el primer query."""
    return create_engine(
        para_sqlalchemy(dsn if dsn is not None else dsn_del_entorno()),
        pool_pre_ping=True,
        pool_size=TAMANO_DEL_POOL,
        max_overflow=DESBORDE_DEL_POOL,
        pool_recycle=RECICLAR_A_LOS,
        future=True,
    )


def conexion_de(motor: Engine) -> Iterator[Connection]:
    """Una conexión con transacción abierta: `commit` si el manejador terminó, `rollback`
    si levantó. Es el cuerpo de la dependencia que FastAPI inyecta en cada endpoint."""
    with motor.begin() as conexion:
        yield conexion
