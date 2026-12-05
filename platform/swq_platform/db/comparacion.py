"""Cómo se compara el esquema declarado con el de una base, en un solo lugar.

Vive separado de `migraciones/env.py` porque ese módulo corre código al importarse —es lo
que Alembic espera de él— y la prueba de deriva necesita estas mismas opciones sin arrancar
una migración. Dos copias de estas opciones serían dos comparaciones distintas, y la que
corre en las pruebas dejaría de ser la que corre en `alembic revision --autogenerate`.
"""

from typing import Any

from .base import METADATOS

PARTICIONES = "telemetry_samples_"


def incluir(nombre: str | None, tipo: str, reflejado: bool) -> bool:
    """Qué objetos de la base entran en la comparación.

    Las particiones de `telemetry_samples` son tablas reales en el catálogo de Postgres
    pero no están declaradas en el modelo, así que sin esto Alembic las vería como tablas
    de sobra y propondría borrarlas en cada migración.
    """
    if tipo == "table" and reflejado and (nombre or "").startswith(PARTICIONES):
        return False
    return not (tipo == "table" and (nombre or "") == "alembic_version")


def _include_object(
    objeto: Any, nombre: str | None, tipo: str, reflejado: bool, comparado: Any
) -> bool:
    return incluir(nombre, tipo, reflejado)


OPCIONES: dict[str, Any] = {
    "target_metadata": METADATOS,
    "include_object": _include_object,
    "compare_type": True,
    "compare_server_default": True,
}
"""`compare_type` y `compare_server_default` no son por omisión y hacen falta: sin ellos la
comparación sólo ve tablas y columnas que aparecen o desaparecen, que es la mitad de las
formas de desincronizarse."""
