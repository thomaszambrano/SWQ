"""La base declarativa y la convención de nombres de las restricciones.

La convención no es cosmética. Sin ella, Postgres le pone a cada restricción el nombre que
le parece, Alembic genera migraciones con esos nombres y una restricción creada por una
migración no se puede volver a encontrar por nombre para borrarla. Con la convención, el
nombre de cada índice, llave y check sale del esquema y es el mismo en todas las bases.
"""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

CONVENCION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_N_name)s",
    "pk": "pk_%(table_name)s",
}

METADATOS = MetaData(naming_convention=CONVENCION)


class Modelo(DeclarativeBase):
    """Base de todas las tablas."""

    metadata = METADATOS

    type_annotation_map: dict[Any, Any] = {  # noqa: RUF012
        datetime: DateTime(timezone=True),
    }
    """Ninguna hora sin zona. Un `timestamp` sin zona en un sistema que recibe de equipos
    en cabina es un dato que no se puede comparar con nada: el equipo manda UTC, el
    servidor corre en UTC y la consola muestra hora local, y la conversión tiene que pasar
    en la orilla y no a mitad de camino."""


def columna_creado_en() -> Mapped[datetime]:
    """`created_at` del servidor. No es la hora del hecho: es cuándo lo supimos."""
    return mapped_column(server_default=func.now(), nullable=False)
