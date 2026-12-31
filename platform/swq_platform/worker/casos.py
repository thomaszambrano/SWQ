"""De un evento aceptado a un caso que alguien atiende. Es la pieza que hace producto.

La regla está en el ADR 030 y vive como valor en `reglas.py`; acá está su aplicación, que
tiene tres partes y conviene leerlas en orden:

1. **Qué eventos abren casos.** Sólo los que `event_kinds.is_detection` marca como tales. Un
   latido o un `trip_start` describen al equipo o al turno, no al conductor. Una cámara
   tapada **sí** es trabajo —`ARQUITECTURA.md` §6 lo llama un caso dirigido al taller— pero
   `cases` no tiene ninguna columna que apunte a un equipo, así que un caso de taller hoy no
   tendría a qué apuntar: queda como la decisión siguiente y por ahora se procesa sin abrir
   nada.
2. **A qué caso pertenece.** Mismo turno, a menos de `ventana` del último evento del caso, y
   el caso con menos de `tope` de edad. Si no hay ninguno, se abre uno.
3. **Qué severidad le toca.** La del peor de sus eventos, y la cantidad sube un escalón.

Todo esto corre dentro de la transacción de la fila del outbox que lo pidió (ADR 029): o el
caso queda escrito y el aviso marcado, o no queda ninguna de las dos cosas.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from ..db.enums import AccionDeCaso, EstadoDeCaso
from ..db.modelos import ActividadDeCaso, Caso, VistaDelCaso
from .turnos import reconciliar_conductor

if TYPE_CHECKING:  # pragma: no cover
    from sqlalchemy import Connection

    from .reglas import ReglaDeAgrupacion

log = logging.getLogger(__name__)


class Efecto(StrEnum):
    """Qué terminó haciendo el manejador. Se cuenta por pasada y sale en el log: es cómo se
    ve que la ventana quedó demasiado corta —muchos `abrio_caso` seguidos del mismo turno—
    sin instrumentar nada aparte."""

    ABRIO_CASO = "abrio_caso"
    AGREGO_AL_CASO = "agrego_al_caso"
    YA_ESTABA = "ya_estaba"
    """El evento ya pertenecía a un caso. Es lo que hace idempotente el reproceso de un
    aviso: la transacción anterior pudo deshacerse después de escribir, o no, y de las dos
    formas el resultado de volver a pasar es el mismo."""
    NO_ES_DETECCION = "no_es_deteccion"
    SIN_TURNO = "sin_turno"
    SIN_EVENTO = "sin_evento"


@dataclass(frozen=True, slots=True)
class _Deteccion:
    event_id: UUID
    occurred_at: datetime
    severity: str
    kind: str
    shift_id: UUID | None
    trip_id: UUID | None
    is_detection: bool


@dataclass(frozen=True, slots=True)
class _Candidato:
    id: UUID
    severity: str
    opened_at: datetime


def agrupar(conexion: Connection, event_id: UUID, regla: ReglaDeAgrupacion) -> Efecto:
    """El manejador de `event_ingested`."""
    evento = _evento(conexion, event_id)
    if evento is None:
        # La llave foránea del outbox lo hace imposible, y aun así se contempla: si alguna
        # vez un barrido de retención borrara eventos, esto sería un `None` y no una
        # excepción que deja la fila reintentándose para siempre.
        log.error("el aviso apunta a un evento que no existe", extra={"event_id": str(event_id)})
        return Efecto.SIN_EVENTO
    if not evento.is_detection:
        return Efecto.NO_ES_DETECCION
    if evento.shift_id is None:
        # El turno es la llave de agrupación y `cases` no guarda el equipo, así que un caso
        # sin turno no se podría volver a encontrar. El equipo acuña el `shift_id` al abrir
        # turno (ADR 014); una detección sin él es un bug de firmware, y acá queda su línea.
        log.warning(
            "detección sin turno: no se puede agrupar",
            extra={"event_id": str(event_id), "kind": evento.kind},
        )
        return Efecto.SIN_TURNO

    if _ya_tiene_caso(conexion, event_id):
        return Efecto.YA_ESTABA

    reconciliar_conductor(conexion, evento.shift_id)

    candidato = _caso_abierto(conexion, evento, regla)
    if candidato is None:
        _abrir(conexion, evento, regla)
        return Efecto.ABRIO_CASO
    _agregar(conexion, candidato, evento, regla)
    return Efecto.AGREGO_AL_CASO


# ------------------------------------------------------------------- leer lo que hay


def _evento(conexion: Connection, event_id: UUID) -> _Deteccion | None:
    """El evento y si su tipo es una detección, en una sola consulta.

    El `join` va por `kind` solo y no por `(kind, family)`: la llave de `event_kinds` es el
    `kind`, y la foránea compuesta de `events` ya garantiza que la familia corresponda.
    """
    fila = conexion.execute(
        text(
            "select e.event_id, e.occurred_at, e.severity, e.kind, e.shift_id, e.trip_id, "
            "k.is_detection from events e join event_kinds k on k.kind = e.kind "
            "where e.event_id = :e"
        ),
        {"e": event_id},
    ).first()
    return None if fila is None else _Deteccion(*fila)


def _ya_tiene_caso(conexion: Connection, event_id: UUID) -> bool:
    """¿Este evento ya pertenece a algún caso?

    Se pregunta antes de buscar candidato y no se delega al `on conflict` de `case_events`,
    porque el conflicto sólo detectaría el caso que ya elegimos. Un evento que entró a un
    caso que desde entonces se resolvió no volvería a ser candidato, y sin esta pregunta
    terminaría en dos casos a la vez.
    """
    return (
        conexion.execute(
            text("select 1 from case_events where event_id = :e"), {"e": event_id}
        ).first()
        is not None
    )


def _caso_abierto(
    conexion: Connection, evento: _Deteccion, regla: ReglaDeAgrupacion
) -> _Candidato | None:
    """El caso del mismo turno al que este evento se pega, si hay uno.

    Los tres límites, que son la regla del ADR 030 vuelta `where`:

    - `resolved_at is null` — un caso resuelto no recibe eventos nuevos. Si llega uno, es un
      hecho que nadie atendió y merece su propio caso.
    - la ventana se mide contra `max(occurred_at)` de los eventos del caso, a los dos lados:
      un lote viejo que llega tarde se pega al caso al que pertenece en vez de abrir uno.
    - `opened_at` dentro del tope, medido contra el evento nuevo.

    El orden es por el último evento y descendente: si dos casos del mismo turno califican
    —solo pasa con eventos que llegan desordenados—, se elige el más cercano en el tiempo.
    """
    fila = conexion.execute(
        text(
            "select c.id, c.severity, c.opened_at from cases c "
            "join case_events ce on ce.case_id = c.id "
            "join events e on e.event_id = ce.event_id "
            "where c.shift_id = :turno and c.resolved_at is null and c.opened_at >= :naciendo "
            "group by c.id, c.severity, c.opened_at "
            "having max(e.occurred_at) between :desde and :hasta "
            "order by max(e.occurred_at) desc limit 1"
        ),
        {
            "turno": evento.shift_id,
            "naciendo": evento.occurred_at - regla.tope,
            "desde": evento.occurred_at - regla.ventana,
            "hasta": evento.occurred_at + regla.ventana,
        },
    ).first()
    return None if fila is None else _Candidato(*fila)


# ------------------------------------------------------------------------- escribir


def _abrir(conexion: Connection, evento: _Deteccion, regla: ReglaDeAgrupacion) -> None:
    """Un caso nuevo, abierto a la hora del evento.

    `opened_at` es la hora del hecho y no la del worker: es lo que hace que el plazo mida el
    tiempo de respuesta y no el retraso de la cola. Un evento que llegó tarde porque el
    equipo estuvo sin red abre un caso con el plazo ya vencido, y eso es correcto —el hecho
    pasó y nadie lo atendió—; ocultarlo sería el modo de falla peor.
    """
    identificador = uuid4()
    severidad = regla.severidad_del_caso([evento.severity])
    conexion.execute(
        insert(Caso).values(
            id=identificador,
            opened_at=evento.occurred_at,
            state=str(EstadoDeCaso.OPEN),
            severity=severidad,
            shift_id=evento.shift_id,
            trip_id=evento.trip_id,
            sla_due_at=evento.occurred_at + regla.plazo(severidad),
        )
    )
    _pegar(conexion, identificador, evento.event_id)
    _anotar(
        conexion,
        identificador,
        AccionDeCaso.OPENED,
        f"abierto por {evento.kind} ({evento.severity})",
    )
    log.info(
        "caso abierto",
        extra={
            "case_id": str(identificador),
            "shift_id": str(evento.shift_id),
            "severity": severidad,
        },
    )


def _agregar(
    conexion: Connection,
    candidato: _Candidato,
    evento: _Deteccion,
    regla: ReglaDeAgrupacion,
) -> None:
    """El evento se pega a un caso que ya existe, y el caso recalcula su severidad."""
    _pegar(conexion, candidato.id, evento.event_id)
    _anotar(
        conexion,
        candidato.id,
        AccionDeCaso.EVENT_ADDED,
        f"{evento.kind} ({evento.severity})",
    )
    _recalcular(conexion, candidato, regla)


def _pegar(conexion: Connection, case_id: UUID, event_id: UUID) -> None:
    """`on conflict do nothing` y no `do update`: no hay nada que actualizar en una fila que
    sólo dice «este evento compone este caso», y `do update` pediría además `update` sobre
    las columnas tocadas, que el worker no tiene."""
    conexion.execute(
        insert(VistaDelCaso).values(case_id=case_id, event_id=event_id).on_conflict_do_nothing()
    )


def _anotar(conexion: Connection, case_id: UUID, accion: AccionDeCaso, nota: str) -> None:
    """Una línea en la auditoría del caso, con `actor` nulo porque el actor es el sistema.

    Nulo y no `"worker"`: la columna es para la persona que hizo algo, y llenarla con el
    nombre de un proceso haría que «qué casos tocó alguien» deje de ser una consulta.
    """
    conexion.execute(insert(ActividadDeCaso).values(case_id=case_id, action=str(accion), note=nota))


def _recalcular(conexion: Connection, candidato: _Candidato, regla: ReglaDeAgrupacion) -> None:
    """La severidad del caso después de sumarle un evento, y su plazo.

    El plazo sale de `opened_at + plazo(severidad)` y no de la hora del evento nuevo: un caso
    que escaló y cuyo plazo nuevo ya pasó **nace vencido**, que es exactamente lo que el
    despachador necesita ver. Recalcularlo desde ahora reiniciaría el reloj cada vez que la
    situación empeora, que es al revés.
    """
    severidades = list(
        conexion.execute(
            text(
                "select e.severity from case_events ce join events e on e.event_id = ce.event_id "
                "where ce.case_id = :c"
            ),
            {"c": candidato.id},
        ).scalars()
    )
    nueva = regla.severidad_del_caso(severidades)
    if nueva == candidato.severity:
        return
    conexion.execute(
        text("update cases set severity = :s, sla_due_at = opened_at + :plazo where id = :c"),
        {"s": nueva, "plazo": regla.plazo(nueva), "c": candidato.id},
    )
    _anotar(
        conexion,
        candidato.id,
        AccionDeCaso.SEVERITY_CHANGED,
        f"severidad {candidato.severity} → {nueva} con {len(severidades)} eventos",
    )
    log.info(
        "severidad del caso escalada",
        extra={"case_id": str(candidato.id), "de": candidato.severity, "a": nueva},
    )
