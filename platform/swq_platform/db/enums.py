"""Los enums que son del servidor y no del contrato.

El contrato describe lo que pasó en la cabina; esto describe lo que hizo la gente con eso.
Son dos vocabularios distintos y mezclarlos fue uno de los errores del sistema anterior:
`alert_type` tenía `somnolencia` y `bostezo` (detección) junto a `road_blockage` y
`unscheduled_stop` (operación), en dos idiomas (`ARQUITECTURA.md` §4.2).
"""

from enum import StrEnum


class EstadoDeCaso(StrEnum):
    """El ciclo de vida de un caso. Es lo que la tabla `alerts` anterior no tenía, y por
    eso aquel backend seguía produciendo "alertas que nadie atiende"."""

    OPEN = "open"
    ASSIGNED = "assigned"
    ACKNOWLEDGED = "acknowledged"
    RESOLVED = "resolved"
    CLOSED = "closed"
    AUTO_CLOSED = "auto_closed"
    """Cerrado por vencimiento, no por alguien. Se distingue de `closed` a propósito: un
    caso que nadie atendió y se cerró solo es una falla operativa y tiene que contarse
    como tal, no desaparecer entre los resueltos."""


class CodigoDeResolucion(StrEnum):
    """Por qué se cerró. Sin esto no hay forma de saber si el detector sirve: un caso
    cerrado puede ser un conductor que de verdad estaba dormido o una falsa alarma, y en
    la tabla se ven iguales."""

    CONFIRMED_TRUE = "confirmed_true"
    FALSE_ALARM = "false_alarm"
    DRIVER_UNREACHABLE = "driver_unreachable"
    DEVICE_FAULT = "device_fault"
    DUPLICATE = "duplicate"
    EXPIRED = "expired"


class AccionDeCaso(StrEnum):
    """Lo que se registra en la auditoría del caso, que es append-only."""

    OPENED = "opened"
    EVENT_ADDED = "event_added"
    ASSIGNED = "assigned"
    ACKNOWLEDGED = "acknowledged"
    NOTE_ADDED = "note_added"
    SEVERITY_CHANGED = "severity_changed"
    RESOLVED = "resolved"
    CLOSED = "closed"
    AUTO_CLOSED = "auto_closed"


class TemaDeOutbox(StrEnum):
    """A qué se suscribe el worker. El outbox en la base existe para que un evento
    aceptado no se pierda si el worker está caído: es el mismo principio del outbox del
    equipo (ADR 020), un nivel más arriba."""

    EVENT_INGESTED = "event_ingested"
    SEQUENCE_GAP = "sequence_gap"
    DEVICE_SILENT = "device_silent"
    CASE_SLA_DUE = "case_sla_due"
