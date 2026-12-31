"""Resolver el `driver_ref` del turno al conductor de la flota.

Es la escritura que la ingesta deliberadamente **no** puede hacer. El equipo manda en
`shift_start` el código que el conductor digitó o escaneó, y la ingesta lo guarda tal cual
en `shifts.driver_ref`; `driver_id` queda nulo porque la ingesta no tiene `update` sobre esa
columna (ADR 024), y no lo tiene porque un equipo mal configurado o robado podría reescribir
a quién pertenece un turno ajeno.

El worker sí puede, y la diferencia no es de confianza sino de naturaleza: resolver una
referencia contra una llave foránea es mecánico. Nadie decide nada. La decisión —quién
maneja de verdad, si el código estaba mal digitado— sigue siendo de la consola, que es la
única con `update (driver_ref)`.

Se corre al agrupar y no en un barrido aparte, por una razón de orden: el caso se abre con
`shift_id`, y la consola lo muestra con el nombre del conductor. Si la reconciliación fuera
un trabajo nocturno, el caso que importa —el de hace treinta segundos— se vería sin dueño.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from uuid import UUID

from sqlalchemy import text

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy import Connection

log = logging.getLogger(__name__)


def reconciliar_conductor(conexion: Connection, shift_id: UUID) -> bool:
    """Pone `shifts.driver_id` si falta y el `driver_ref` resuelve. Cierto si lo puso.

    Las tres salidas tempranas son las tres cosas que no hay que hacer:

    - si `driver_id` ya está, no se vuelve a escribir: lo pudo haber puesto la consola
      corrigiendo un código mal digitado, y sobreescribirlo con el original desharía la
      corrección en el turno siguiente;
    - si `driver_ref` es nulo, no hay nada que resolver —un turno abierto sin identificación
      es un turno sin identificar, no un error—;
    - si el código no existe en `drivers`, el turno se queda sin dueño y se registra. Un
      conductor desconocido es un problema de datos maestros y no una razón para que los
      eventos de ocho horas de ruta no se agrupen.
    """
    turno = conexion.execute(
        text("select driver_id, driver_ref from shifts where id = :s"), {"s": shift_id}
    ).first()
    if turno is None or turno.driver_id is not None or turno.driver_ref is None:
        return False

    conductor = conexion.execute(
        text("select id from drivers where external_ref = :r"), {"r": turno.driver_ref}
    ).scalar()
    if conductor is None:
        log.warning(
            "el turno trae un conductor que no está en la flota",
            extra={"shift_id": str(shift_id), "driver_ref": turno.driver_ref},
        )
        return False

    # El `and driver_id is null` no es redundante con la lectura de arriba: entre las dos
    # consultas cabe la consola asignando el turno a mano, y la escritura de una persona no
    # la pisa un proceso.
    resultado = conexion.execute(
        text("update shifts set driver_id = :c where id = :s and driver_id is null"),
        {"c": conductor, "s": shift_id},
    )
    return resultado.rowcount == 1
