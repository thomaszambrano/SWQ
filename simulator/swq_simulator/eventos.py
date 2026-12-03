"""Cómo el equipo simulado arma un sobre, y por qué eso vive en un solo lugar.

El sobre tiene catorce campos y cuatro validadores cruzados. Armarlo a mano en cada sitio
que emite un evento es cómo se produce el bug clásico del equipo: `family` que no
corresponde al `kind`, `trip_id` sin `shift_id`, `seq` repetida. Acá se arma una vez, se
valida siempre, y lo que llega a la cola ya es un evento del contrato.

`severity` sale de una tabla por tipo y no se calcula: es una **política del equipo**, no
una propiedad del hecho. El que emite puede pasarla explícita cuando el nivel del hecho la
cambia —una somnolencia leve no pita igual que una severa—, y eso es exactamente lo que el
ADR 020 separa de la clase de descarte: `severity` dice qué tan grave es para el conductor,
la clase dice qué tan reconstruible es el dato. No son lo mismo y por eso son dos tablas.
"""

from datetime import datetime
from uuid import UUID

from swq_contracts import Event, EventPayload, Severity, new_event_id

SEVERIDAD_POR_TIPO: dict[str, Severity] = {
    # Lo que el detector vio o infirió.
    "prolonged_eye_closure": Severity.WARNING,
    "perclos_high": Severity.WARNING,
    "drowsiness_detected": Severity.CRITICAL,
    "gaze_off_road": Severity.WARNING,
    # Una transición de monitoreo es información: no hay nada que el conductor deba hacer.
    "monitoring_state_changed": Severity.INFO,
    # El ciclo de la alerta. Que no responda y que no se pueda entregar son los dos graves:
    # un parlante en silencio convierte el producto en una pantalla decorativa.
    "alert_raised": Severity.WARNING,
    "alert_escalated": Severity.CRITICAL,
    "alert_acknowledged": Severity.INFO,
    "alert_timeout": Severity.CRITICAL,
    "alert_delivery_failed": Severity.CRITICAL,
    # Operación y telemetría.
    "shift_start": Severity.INFO,
    "shift_end": Severity.INFO,
    "trip_start": Severity.INFO,
    "trip_end": Severity.INFO,
    "odometer_sample": Severity.INFO,
    "heartbeat": Severity.INFO,
    # El equipo en problemas: grave, pero no es el conductor quien actúa.
    "device_fault": Severity.WARNING,
}
"""La severidad por omisión de cada tipo. Con prueba de totalidad contra `PAYLOADS`.

Igual que la tabla de clases del ADR 020: un tipo nuevo del contrato rompe una prueba en vez
de heredar una severidad por omisión que nadie eligió.
"""


def severidad_de(payload: EventPayload) -> Severity:
    return SEVERIDAD_POR_TIPO[str(payload.kind)]


def armar(
    payload: EventPayload,
    *,
    device_id: str,
    seq: int,
    uptime_ms: int,
    occurred_at: datetime,
    detector_version: str,
    thresholds_version: str,
    severity: Severity | None = None,
    shift_id: UUID | None = None,
    trip_id: UUID | None = None,
    episode_id: UUID | None = None,
) -> Event:
    """Un evento completo y válido, o una excepción. Nunca un evento a medias.

    `event_id` se deriva de la hora que el equipo **cree** que es, porque es la única que
    tiene. Si el reloj está desviado, el UUIDv7 queda desviado igual, y eso no es un
    descuido: es el dato que el servidor necesita para medir el desvío contra `received_at`.
    """
    return Event(
        event_id=new_event_id(int(occurred_at.timestamp() * 1_000)),
        device_id=device_id,
        seq=seq,
        occurred_at=occurred_at,
        uptime_ms=uptime_ms,
        detector_version=detector_version,
        thresholds_version=thresholds_version,
        family=type(payload).family,
        severity=severity or severidad_de(payload),
        shift_id=shift_id,
        trip_id=trip_id,
        episode_id=episode_id,
        payload=payload,
    )
