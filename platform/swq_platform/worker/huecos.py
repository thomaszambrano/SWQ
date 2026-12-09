"""Un hueco en `seq`, mirado por segunda vez.

La ingesta escribe el aviso en el momento en que nota que falta un rango, y su propia
documentación dice por qué eso no alcanza: «un hueco se puede llenar después —un lote viejo
que llega tarde es exactamente eso—, así que lo que se escribe es "faltaba este rango a esta
hora" y no "se perdió". El worker vuelve a mirar antes de alertar.» Éste es ese segundo
mirar.

La segunda pregunta es la del ADR 020, y es la que distingue dos incidentes que se ven
iguales en la tabla: **¿el hueco está explicado?** Un equipo cuyo outbox se llena descarta
eventos y lo **anuncia** con un `device_fault` de `storage_full`; nunca descarta en silencio.
Un hueco con esa falla al lado es un equipo que estuvo demasiado tiempo sin red y lo dijo:
se investiga mirando la cobertura de la ruta. Un hueco sin nada que lo explique es otra cosa
—un evento que se perdió entre el aparato y la base, o un `seq` que el firmware salteó— y se
investiga mirando el software.

El veredicto se escribe en el `payload` de la misma fila del outbox que lo pidió, así que
«cuántos huecos se explicaron esta semana y cuántos no» es una consulta. Es la única
escritura del worker sobre un `payload`, y es sobre una fila de cola: la evidencia —`events`—
el worker no la puede tocar ni con `update` sobre la tabla entera.
"""

from __future__ import annotations

import json
import logging
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sqlalchemy import text

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy import Connection

log = logging.getLogger(__name__)

FALLA_QUE_EXPLICA = "storage_full"
"""La única falla que explica un hueco. Las otras del contrato —cámara, térmica, energía,
carga del modelo, IMU— degradan el monitoreo pero no borran eventos ya encolados."""


class Veredicto(StrEnum):
    SE_LLENO = "se_lleno"
    """El rango está completo ahora: un lote viejo llegó después del aviso. No es pérdida."""
    EXPLICADO = "explicado"
    """Sigue faltando, y el equipo anunció que su outbox se llenó (ADR 020)."""
    SIN_EXPLICAR = "sin_explicar"
    """Sigue faltando y nadie lo anunció. Es lo único de los tres que es una mala noticia."""


_REGISTRO = {
    Veredicto.SE_LLENO: log.info,
    Veredicto.EXPLICADO: log.warning,
    Veredicto.SIN_EXPLICAR: log.error,
}
"""Tres niveles para tres hechos distintos. Un hueco que se llenó no es una alerta, y uno
sin explicar no es una advertencia: es el único de los tres que significa que se perdió
evidencia y nadie sabe por qué."""


def revisar_hueco(
    conexion: Connection,
    fila_id: int,
    device_id: str | None,
    payload: dict[str, Any],
    margen: int,
) -> Veredicto:
    """El manejador de `sequence_gap`. Devuelve el veredicto y lo deja escrito en la fila."""
    desde, hasta = _rango(payload)
    if device_id is None:
        raise ValueError(f"el aviso de hueco {fila_id} no dice de qué equipo es")

    faltan = _faltantes(conexion, device_id, desde, hasta)
    if not faltan:
        veredicto = Veredicto.SE_LLENO
        falla = None
    else:
        falla = _falla_que_lo_explica(conexion, device_id, desde, hasta, margen)
        veredicto = Veredicto.EXPLICADO if falla is not None else Veredicto.SIN_EXPLICAR

    _REGISTRO[veredicto](
        "hueco revisado",
        extra={
            "device_id": device_id,
            "desde": desde,
            "hasta": hasta,
            "faltan": len(faltan),
            "veredicto": str(veredicto),
        },
    )

    conexion.execute(
        text("update outbox set payload = cast(:p as jsonb) where id = :i"),
        {
            "i": fila_id,
            "p": json.dumps(
                payload
                | {
                    "veredicto": str(veredicto),
                    "faltan_ahora": len(faltan),
                    "explicado_por": falla,
                }
            ),
        },
    )
    return veredicto


def _rango(payload: dict[str, Any]) -> tuple[int, int]:
    """`desde` y `hasta` del aviso, exigidos y no adivinados.

    Un aviso sin ellos es un aviso que no se puede verificar, y tratarlo como «de 0 a 0»
    produciría un veredicto inventado. Mejor que la fila falle y se vea.
    """
    try:
        desde, hasta = int(payload["desde"]), int(payload["hasta"])
    except (KeyError, TypeError, ValueError) as error:
        raise ValueError(f"el aviso de hueco no trae un rango usable: {payload!r}") from error
    if hasta < desde:
        raise ValueError(f"el rango del hueco está al revés: {desde}..{hasta}")
    return desde, hasta


def _faltantes(conexion: Connection, device_id: str, desde: int, hasta: int) -> list[int]:
    presentes = set(
        conexion.execute(
            text("select seq from events where device_id = :d and seq between :lo and :hi"),
            {"d": device_id, "lo": desde, "hi": hasta},
        ).scalars()
    )
    return [seq for seq in range(desde, hasta + 1) if seq not in presentes]


def _falla_que_lo_explica(
    conexion: Connection, device_id: str, desde: int, hasta: int, margen: int
) -> str | None:
    """El `device_fault` de `storage_full` más cercano al hueco, si hay uno.

    Se busca por `seq` y no por hora: el `seq` es del mismo equipo y monótono, así que la
    cercanía en la secuencia es cercanía en la cola del aparato, que es justo lo que se
    quiere medir. Por hora habría que elegir una ventana de reloj y acertarle con el
    desfase, que es el dato que menos confianza merece en un equipo sin red.
    """
    fila = conexion.execute(
        text(
            "select seq from events where device_id = :d and kind = 'device_fault' "
            "and payload ->> 'fault' = :falla and seq between :lo and :hi order by seq limit 1"
        ),
        {
            "d": device_id,
            "falla": FALLA_QUE_EXPLICA,
            "lo": desde - margen,
            "hi": hasta + margen,
        },
    ).first()
    return None if fila is None else FALLA_QUE_EXPLICA
