"""El entorno de Alembic.

Flaco a propósito: lo único que decide acá es de dónde sale el DSN y si hay una conexión
prestada. Qué se compara y cómo vive en `db/comparacion.py`, porque las pruebas necesitan
esas mismas opciones y este módulo corre una migración en cuanto se importa.
"""

from typing import Any

from alembic import context
from sqlalchemy import Connection, create_engine, pool

from swq_platform.db import modelos as _modelos  # noqa: F401  (registra las tablas)
from swq_platform.db.comparacion import OPCIONES
from swq_platform.db.dsn import dsn_de_superusuario, para_sqlalchemy


def url() -> str:
    """El DSN. `-x url=...` gana, para migrar una base concreta sin tocar el entorno."""
    argumentos: dict[str, str] = context.get_x_argument(as_dictionary=True)
    return argumentos.get("url") or dsn_de_superusuario()


def prestada(nombre: str) -> Any:
    """Lo que las pruebas inyectan: una conexión ya abierta, para migrar adentro de su
    propia transacción en vez de abrir otra."""
    atributos: dict[str, Any] = getattr(context.config, "attributes", {})
    return atributos.get(nombre)


def offline() -> None:
    context.configure(
        url=url(), literal_binds=True, dialect_opts={"paramstyle": "named"}, **OPCIONES
    )
    with context.begin_transaction():
        context.run_migrations()


def online() -> None:
    conexion: Connection | None = prestada("connection")
    if conexion is not None:
        _migrar(conexion)
        return
    motor = create_engine(para_sqlalchemy(url()), poolclass=pool.NullPool)
    with motor.connect() as abierta:
        _migrar(abierta)
    motor.dispose()


def _migrar(conexion: Connection) -> None:
    context.configure(connection=conexion, **OPCIONES)
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():
    offline()
else:
    online()
