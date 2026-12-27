"""Los enums que son del servidor y no del contrato.

El contrato describe lo que pasó en la cabina; esto describe lo que hizo la gente con eso.
Son dos vocabularios distintos y mezclarlos fue uno de los errores del sistema anterior:
`alert_type` tenía `somnolencia` y `bostezo` (detección) junto a `road_blockage` y
`unscheduled_stop` (operación), en dos idiomas (`ARQUITECTURA.md` §4.2).
"""

from enum import StrEnum

from swq_contracts import Severity

ORDEN_DE_SEVERIDAD = (Severity.INFO, Severity.WARNING, Severity.CRITICAL)
"""De menos a más grave.

Está acá y no en el contrato porque es una opinión del servidor sobre un vocabulario del
contrato. `swq_contracts` declara que hay tres severidades y qué significan; que una sea
mayor que otra es una decisión de operación, y el día que el orden cambie —una cuarta
severidad entre `warning` y `critical`, por ejemplo— lo que tiene que cambiar es el
servidor, no el sobre que firma un equipo con firmware de hace un año.

La usan dos cosas con propósito distinto y por eso vive una sola vez: el worker, para decir
cuál es la peor severidad de un caso (ADR 030), y la cola de `ops-api`, para construir el
`order by` que pone los críticos arriba (ADR 032). Duplicar una tupla de tres elementos es
barato hasta el día que una de las dos copias se reordena.
"""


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
    RELEASED = "released"
    """Devuelto a la cola. Es una acción y no la ausencia de una: sin esta fila, un caso que
    cambia de dueño se ve en la tabla como un `assigned_to` que cambió solo (ADR 035)."""

    ACKNOWLEDGED = "acknowledged"
    NOTE_ADDED = "note_added"
    SEVERITY_CHANGED = "severity_changed"
    RESOLVED = "resolved"
    CLOSED = "closed"
    AUTO_CLOSED = "auto_closed"


class TemaDeOutbox(StrEnum):
    """A qué se suscribe el worker. El outbox en la base existe para que un evento
    aceptado no se pierda si el worker está caído: es el mismo principio del outbox del
    equipo (ADR 020), un nivel más arriba.

    Son dos y no cuatro desde el ADR 031. `device_silent` y `case_sla_due` estuvieron acá
    desde la primera migración sin que nadie los escribiera, porque a los dos los dispara
    el paso del tiempo y no una transacción: a las 10:05 nadie abre una conexión y sin
    embargo el caso abierto a las 10:00 ya venció. Un tema que ningún autor puede encolar
    no es un tema, y lo que hace falta ahí es un barrido —`worker/barrido.py`—, no una
    fila. El día que haya a quién notificarle, esa sí es una transacción y vuelve a hacer
    falta un tema.
    """

    EVENT_INGESTED = "event_ingested"
    SEQUENCE_GAP = "sequence_gap"
