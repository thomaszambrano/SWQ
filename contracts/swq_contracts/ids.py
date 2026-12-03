"""Generación de UUIDv7.

El contrato exige v7 y no v4 porque v7 lleva el tiempo en los primeros 48 bits: ordena
por inserción, no fragmenta el índice de Postgres, y permite partir por rango de fecha
sin una columna aparte. Con millones de eventos al día eso deja de ser un detalle.

La biblioteca estándar de Python 3.13 no genera v7 (llega en 3.14), así que se arma a
mano. Son veinte líneas y evita una dependencia para esto.
"""

import secrets
import time
from uuid import UUID

_MS_MAXIMO = (1 << 48) - 1


def new_event_id(at_ms: int | None = None) -> UUID:
    """Un UUIDv7 nuevo. `at_ms` es milisegundos Unix, para pruebas deterministas."""
    ms = time.time_ns() // 1_000_000 if at_ms is None else at_ms
    if not 0 <= ms <= _MS_MAXIMO:
        raise ValueError(f"marca de tiempo fuera del rango de 48 bits: {ms}")

    crudo = bytearray(ms.to_bytes(6, "big") + secrets.token_bytes(10))
    crudo[6] = (crudo[6] & 0x0F) | 0x70  # versión 7
    crudo[8] = (crudo[8] & 0x3F) | 0x80  # variante RFC 4122
    return UUID(bytes=bytes(crudo))


def timestamp_ms(event_id: UUID) -> int:
    """Los milisegundos Unix embutidos en un UUIDv7."""
    if event_id.version != 7:
        raise ValueError(f"no es un UUIDv7: versión {event_id.version}")
    return int.from_bytes(event_id.bytes[:6], "big")
