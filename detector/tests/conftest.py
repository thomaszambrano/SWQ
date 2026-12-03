"""Fábrica de eventos legales para las pruebas del arnés.

**Por qué los eventos de prueba se construyen y no se escriben a mano.** El corpus dorado
de `contracts/golden/` es la especificación del contrato y se escribe a mano a propósito.
Acá se prueba otra cosa: que las métricas cuenten bien sobre *secuencias* de decenas de
eventos con offsets elegidos. Escribir eso a mano haría que las pruebas midan la paciencia
de quien las escribe, y los eventos que salen de la fábrica siguen siendo eventos que el
contrato valida — si dejan de serlo, la fábrica explota en el constructor.
"""

from datetime import UTC, datetime, timedelta

import pytest

from swq_contracts import (
    ContributingSignal,
    DrowsinessDetected,
    DrowsinessLevel,
    Event,
    EventPayload,
    GazeDirection,
    GazeOffRoad,
    MonitoringChangeReason,
    MonitoringQuality,
    MonitoringState,
    MonitoringStateChanged,
    PerclosHigh,
    ProlongedEyeClosure,
    Severity,
    new_event_id,
)

INICIO = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
"""Hora de pared de t=0 del clip. Fija, para que las pruebas no dependan de hoy."""

EQUIPO = "dev_0123456789abcdef"
DETECTOR = "0.1.0"
UMBRALES = "0.1.0"

RAZON_POR_ESTADO: dict[MonitoringState, MonitoringChangeReason] = {
    MonitoringState.ACTIVE: MonitoringChangeReason.RECOVERED,
    MonitoringState.NO_FACE: MonitoringChangeReason.DRIVER_ABSENT,
    MonitoringState.FACE_PARTIAL: MonitoringChangeReason.HEAD_TURNED,
    MonitoringState.CAMERA_BLOCKED: MonitoringChangeReason.LENS_OCCLUDED,
    MonitoringState.LOW_LIGHT: MonitoringChangeReason.INSUFFICIENT_LIGHT,
    MonitoringState.LOW_CONFIDENCE: MonitoringChangeReason.MODEL_CONFIDENCE_LOW,
    MonitoringState.CAMERA_DISCONNECTED: MonitoringChangeReason.CAMERA_ERROR,
}
"""Una razón plausible para cada estado de destino.

El contrato exige que `reason=recovered` y `to_state=active` vayan juntos o no vayan. Elegir
la razón a mano en cada prueba no prueba nada y se rompe sola, así que la fábrica la deduce
del destino y las pruebas que de verdad miran la razón la pasan explícita.
"""


class Fabrica:
    """Arma eventos con `seq` consecutivo y `uptime_ms` coherente con el offset."""

    def __init__(self, inicio: datetime = INICIO, seq_inicial: int = 0) -> None:
        self.inicio = inicio
        self._seq = seq_inicial

    def evento(
        self,
        payload: EventPayload,
        offset_ms: int,
        *,
        severity: Severity = Severity.WARNING,
        detector_version: str = DETECTOR,
        thresholds_version: str = UMBRALES,
        device_id: str = EQUIPO,
        uptime_ms: int | None = None,
        occurred_at: datetime | None = None,
    ) -> Event:
        seq = self._seq
        self._seq += 1
        return Event(
            event_id=new_event_id(at_ms=1_764_763_200_000 + offset_ms + seq),
            device_id=device_id,
            seq=seq,
            occurred_at=occurred_at or self.inicio + timedelta(milliseconds=offset_ms),
            uptime_ms=offset_ms if uptime_ms is None else uptime_ms,
            detector_version=detector_version,
            thresholds_version=thresholds_version,
            family=type(payload).family,
            severity=severity,
            payload=payload,
        )

    # Los cuatro tipos que el arnés empareja, más la transición de estado. Los valores que
    # no son el offset son los mínimos legales: acá nada mide la calidad del payload.

    def cierre(self, offset_ms: int, closure_ms: int = 900, **extra: object) -> Event:
        payload = ProlongedEyeClosure(
            confidence=0.9, monitoring_quality=MonitoringQuality.GOOD, closure_ms=closure_ms
        )
        return self.evento(payload, offset_ms, **extra)  # type: ignore[arg-type]

    def perclos_alto(self, offset_ms: int, perclos: float = 0.30, **extra: object) -> Event:
        payload = PerclosHigh(
            confidence=0.9,
            monitoring_quality=MonitoringQuality.GOOD,
            perclos=perclos,
            window_s=60,
            threshold=0.15,
        )
        return self.evento(payload, offset_ms, **extra)  # type: ignore[arg-type]

    def somnolencia(
        self,
        offset_ms: int,
        nivel: DrowsinessLevel = DrowsinessLevel.MODERATE,
        **extra: object,
    ) -> Event:
        payload = DrowsinessDetected(
            confidence=0.9,
            monitoring_quality=MonitoringQuality.GOOD,
            level=nivel,
            contributing_signals=(ContributingSignal.PERCLOS, ContributingSignal.EYE_CLOSURE),
        )
        return self.evento(payload, offset_ms, **extra)  # type: ignore[arg-type]

    def mirada(self, offset_ms: int, duration_ms: int = 2_000, **extra: object) -> Event:
        payload = GazeOffRoad(
            confidence=0.8,
            monitoring_quality=MonitoringQuality.GOOD,
            duration_ms=duration_ms,
            direction=GazeDirection.RIGHT,
        )
        return self.evento(payload, offset_ms, **extra)  # type: ignore[arg-type]

    def cambio(
        self,
        offset_ms: int,
        desde: MonitoringState,
        hacia: MonitoringState,
        previo_ms: int,
        *,
        reason: MonitoringChangeReason | None = None,
        **extra: object,
    ) -> Event:
        payload = MonitoringStateChanged(
            from_state=desde,
            to_state=hacia,
            reason=reason or RAZON_POR_ESTADO[hacia],
            previous_state_duration_ms=previo_ms,
        )
        return self.evento(payload, offset_ms, **extra)  # type: ignore[arg-type]


@pytest.fixture
def fabrica() -> Fabrica:
    return Fabrica()
