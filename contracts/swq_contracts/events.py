"""Los 17 tipos de evento, en 6 familias.

Un principio manda sobre toda esta taxonomía: **lo observado se separa de lo inferido.**
Una cámara observa un párpado cerrado; *infiere* somnolencia. Fundir las dos cosas es
cómo el sistema anterior terminó con un score de 0 a 100 que no se podía falsificar.

Tres cosas que deliberadamente NO son eventos:

- **El microsueño.** Desde una cámara nunca se observa un microsueño: se observa cierre
  de párpado. Con `prolonged_eye_closure` (duración medida) y `drowsiness_detected`
  (nivel inferido) el instante queda descrito. "Microsueño" nombra el *caso*, que es
  donde lo lee una persona.
- **El bostezo y el cabeceo.** Un bostezo aislado no es un incidente. Son señales que
  alimentan la inferencia y viajan en la telemetría de ±30 s, para poder explicar por
  qué alertó.
- **`device_offline`.** El equipo no puede emitirlo: si está desconectado, no manda nada.
  El servidor lo deriva de los heartbeats que faltan.
"""

from typing import Annotated, ClassVar, Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .enums import (
    AcknowledgeMethod,
    AlertChannel,
    AlertLevel,
    ContributingSignal,
    DeliveryFailureReason,
    DeviceFault,
    DrowsinessLevel,
    EscalationReason,
    Eye,
    Family,
    GazeDirection,
    IdentificationMethod,
    MonitoringChangeReason,
    MonitoringQuality,
    MonitoringState,
    OdometerSource,
    ShiftEndReason,
)


class Payload(BaseModel):
    """Base de todo payload.

    `extra="forbid"` es deliberado: un campo que el equipo manda y el contrato no conoce
    es un error de versión que hay que ver, no un dato que se traga en silencio. La
    tolerancia a lo desconocido vive un nivel arriba, donde un *tipo* entero que no se
    reconoce se guarda crudo.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    family: ClassVar[Family]


class Detection(Payload):
    """Lo que el detector vio o infirió, con lo que hace falta para auditarlo.

    `confidence` y `monitoring_quality` van acá y no en el sobre: para un `shift_start`
    no significan nada, y un campo que viene nulo en diez de diecisiete tipos es ruido.

    El contexto del vehículo es opcional porque hoy no hay telemetría del vehículo, pero
    va en el contrato desde v1: un cierre de ojos a 80 km/h no es el mismo hecho que uno
    con el camión detenido, y agregarlo después significa un histórico incomparable.
    """

    confidence: float = Field(ge=0.0, le=1.0)
    monitoring_quality: MonitoringQuality
    speed_kmh: float | None = Field(default=None, ge=0.0, le=200.0)
    odometer_km: float | None = Field(default=None, ge=0.0)


# --------------------------------------------------------------------------- drowsiness


class ProlongedEyeClosure(Detection):
    """Observado: el párpado estuvo cerrado tanto tiempo.

    El límite inferior son 300 ms porque un parpadeo normal dura entre 100 y 150 ms. El
    rango que importa para microsueño empieza en 800 ms, no en los 3 o 4 segundos que
    usaba el sistema anterior: a los 3 segundos a 80 km/h el camión ya recorrió 66 metros.
    """

    family: ClassVar[Family] = Family.DROWSINESS
    kind: Literal["prolonged_eye_closure"] = "prolonged_eye_closure"

    closure_ms: int = Field(ge=300, le=60_000)
    eye: Eye = Eye.BOTH


class PerclosHigh(Detection):
    """Observado: la proporción de tiempo con el ojo cerrado pasó el umbral.

    `window_s` y `threshold` viajan con el evento porque sin ellos el número no significa
    nada: un PERCLOS de 0,25 en 30 segundos y uno en 300 son hechos distintos.
    """

    family: ClassVar[Family] = Family.DROWSINESS
    kind: Literal["perclos_high"] = "perclos_high"

    perclos: float = Field(ge=0.0, le=1.0)
    window_s: int = Field(ge=10, le=300)
    threshold: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _el_valor_supera_el_umbral(self) -> Self:
        if self.perclos <= self.threshold:
            raise ValueError(
                f"perclos_high con perclos={self.perclos} que no supera "
                f"threshold={self.threshold}: no hay nada que reportar"
            )
        return self


class DrowsinessDetected(Detection):
    """Inferido: el modelo temporal concluyó un nivel de somnolencia.

    Es el único evento de la familia que es una conclusión y no una medición, y por eso
    es el único que lleva `contributing_signals`: un nivel sin las señales que lo
    produjeron no es auditable, y ahí es donde el sistema anterior se volvió opaco.
    """

    family: ClassVar[Family] = Family.DROWSINESS
    kind: Literal["drowsiness_detected"] = "drowsiness_detected"

    level: DrowsinessLevel
    contributing_signals: tuple[ContributingSignal, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _alerta_no_es_una_deteccion(self) -> Self:
        if self.level is DrowsinessLevel.ALERT:
            raise ValueError(
                "drowsiness_detected con level=alert es una contradicción: "
                "un conductor despierto no es una detección de somnolencia"
            )
        return self


# -------------------------------------------------------------------------- distraction


class GazeOffRoad(Detection):
    """Observado: la mirada salió de la vía durante tanto tiempo."""

    family: ClassVar[Family] = Family.DISTRACTION
    kind: Literal["gaze_off_road"] = "gaze_off_road"

    duration_ms: int = Field(ge=200, le=60_000)
    direction: GazeDirection


# ------------------------------------------------------------------------ observability


class MonitoringStateChanged(Payload):
    """Una transición de la máquina de monitoreo. Un solo tipo, no seis.

    Reemplaza a `no_face`, `camera_blocked`, `low_confidence`, `camera_disconnected` y a
    los dos eventos de recuperación. Es estrictamente más informativo, porque lleva la
    transición y no sólo el estado, y permite calcular los **kilómetros no monitoreados**
    reproduciendo las transiciones — que es el denominador de la métrica principal.
    """

    family: ClassVar[Family] = Family.OBSERVABILITY
    kind: Literal["monitoring_state_changed"] = "monitoring_state_changed"

    from_state: MonitoringState
    to_state: MonitoringState
    reason: MonitoringChangeReason
    previous_state_duration_ms: int = Field(ge=0)

    @model_validator(mode="after")
    def _es_una_transicion_de_verdad(self) -> Self:
        if self.from_state is self.to_state:
            raise ValueError(
                f"monitoring_state_changed de {self.from_state} a sí mismo no es una transición"
            )
        return self

    @model_validator(mode="after")
    def _recovered_solo_hacia_active(self) -> Self:
        volvio = self.reason is MonitoringChangeReason.RECOVERED
        if volvio != (self.to_state is MonitoringState.ACTIVE):
            raise ValueError(
                "reason=recovered y to_state=active van juntos o no van: "
                f"reason={self.reason}, to_state={self.to_state}"
            )
        return self


# --------------------------------------------------------------------------- interaction


class AlertRaised(Payload):
    """Lo que el equipo decidió hacer, separado de lo que el detector vio.

    La separación parece redundante y no lo es: permite cambiar la política de alertas sin
    invalidar el histórico, y responder "de cada diez detecciones, ¿cuántas pitaron, y
    cuántas de esas tuvieron respuesta?". En el sistema anterior estaban fundidas.
    """

    family: ClassVar[Family] = Family.INTERACTION
    kind: Literal["alert_raised"] = "alert_raised"

    alert_id: UUID
    trigger_event_id: UUID
    level: AlertLevel
    channels: tuple[AlertChannel, ...] = Field(min_length=1)


class AlertEscalated(Payload):
    family: ClassVar[Family] = Family.INTERACTION
    kind: Literal["alert_escalated"] = "alert_escalated"

    alert_id: UUID
    from_level: AlertLevel
    to_level: AlertLevel
    reason: EscalationReason

    @model_validator(mode="after")
    def _escalar_es_subir(self) -> Self:
        if not (self.from_level is AlertLevel.SOFT and self.to_level is AlertLevel.HARD):
            raise ValueError(
                f"alert_escalated de {self.from_level} a {self.to_level} no es una escalada"
            )
        return self


class AlertAcknowledged(Payload):
    """El conductor respondió. Reemplaza al ambiguo `driver_confirmed`, que no distinguía
    entre "confirmó que recibió" y "confirmó que estaba dormido"."""

    family: ClassVar[Family] = Family.INTERACTION
    kind: Literal["alert_acknowledged"] = "alert_acknowledged"

    alert_id: UUID
    method: AcknowledgeMethod
    latency_ms: int = Field(ge=0)


class AlertTimeout(Payload):
    """El conductor no respondió. Que no responda es una señal, no una ausencia de dato:
    es justo el caso que más importa escalar."""

    family: ClassVar[Family] = Family.INTERACTION
    kind: Literal["alert_timeout"] = "alert_timeout"

    alert_id: UUID
    waited_ms: int = Field(ge=0)


class AlertDeliveryFailed(Payload):
    """La alerta no se pudo entregar. Sin este evento, un parlante en silencio convierte
    el producto en una pantalla decorativa y nadie se enteraría."""

    family: ClassVar[Family] = Family.INTERACTION
    kind: Literal["alert_delivery_failed"] = "alert_delivery_failed"

    alert_id: UUID
    channel: AlertChannel
    reason: DeliveryFailureReason


# ---------------------------------------------------------------------------- operation


class ShiftStart(Payload):
    """El único evento donde se afirma una identidad.

    `driver_ref` es la referencia que el conductor digitó o escaneó — un código de
    empleado, no un nombre. El servidor la resuelve contra su tabla al ingerir. Así el
    dato personal vive en una tabla en vez de en millones de filas.
    """

    family: ClassVar[Family] = Family.OPERATION
    kind: Literal["shift_start"] = "shift_start"

    driver_ref: str = Field(min_length=1, max_length=64)
    method: IdentificationMethod


class ShiftEnd(Payload):
    family: ClassVar[Family] = Family.OPERATION
    kind: Literal["shift_end"] = "shift_end"

    reason: ShiftEndReason
    duration_s: int = Field(ge=0)


class TripStart(Payload):
    family: ClassVar[Family] = Family.OPERATION
    kind: Literal["trip_start"] = "trip_start"

    odometer_km: float | None = Field(default=None, ge=0.0)


class TripEnd(Payload):
    """`monitored_distance_km` es el denominador de la métrica principal.

    Va en el contrato desde v1 y no se calcula después, porque es lo que evita el
    incentivo perverso: normalizar los incidentes sobre el kilometraje total premiaría al
    vehículo con la cámara tapada.
    """

    family: ClassVar[Family] = Family.OPERATION
    kind: Literal["trip_end"] = "trip_end"

    distance_km: float = Field(ge=0.0)
    monitored_distance_km: float = Field(ge=0.0)
    duration_s: int = Field(ge=0)
    odometer_km: float | None = Field(default=None, ge=0.0)

    @model_validator(mode="after")
    def _lo_monitoreado_cabe_en_lo_recorrido(self) -> Self:
        if self.monitored_distance_km > self.distance_km:
            raise ValueError(
                f"monitored_distance_km={self.monitored_distance_km} mayor que "
                f"distance_km={self.distance_km}: no se puede monitorear más de lo recorrido"
            )
        return self


class OdometerSample(Payload):
    family: ClassVar[Family] = Family.OPERATION
    kind: Literal["odometer_sample"] = "odometer_sample"

    odometer_km: float = Field(ge=0.0)
    source: OdometerSource


# ------------------------------------------------------------------------------- health


class Heartbeat(Payload):
    """El latido lleva `pending_events` a propósito.

    Es cómo el servidor sabe que un equipo tiene cola sin entregar, sin esperar a que la
    entregue. `monitoring_state` viaja también acá para poder reconstruir el estado sin
    depender de haber recibido todas las transiciones.
    """

    family: ClassVar[Family] = Family.HEALTH
    kind: Literal["heartbeat"] = "heartbeat"

    uptime_s: int = Field(ge=0)
    storage_free_mb: int = Field(ge=0)
    pending_events: int = Field(ge=0)
    monitoring_state: MonitoringState
    battery_pct: int | None = Field(default=None, ge=0, le=100)


class DeviceFaultReported(Payload):
    family: ClassVar[Family] = Family.HEALTH
    kind: Literal["device_fault"] = "device_fault"

    fault: DeviceFault
    detail: str = Field(max_length=200)
    recoverable: bool


EventPayload = Annotated[
    ProlongedEyeClosure
    | PerclosHigh
    | DrowsinessDetected
    | GazeOffRoad
    | MonitoringStateChanged
    | AlertRaised
    | AlertEscalated
    | AlertAcknowledged
    | AlertTimeout
    | AlertDeliveryFailed
    | ShiftStart
    | ShiftEnd
    | TripStart
    | TripEnd
    | OdometerSample
    | Heartbeat
    | DeviceFaultReported,
    Field(discriminator="kind"),
]

PAYLOADS: tuple[type[Payload], ...] = (
    ProlongedEyeClosure,
    PerclosHigh,
    DrowsinessDetected,
    GazeOffRoad,
    MonitoringStateChanged,
    AlertRaised,
    AlertEscalated,
    AlertAcknowledged,
    AlertTimeout,
    AlertDeliveryFailed,
    ShiftStart,
    ShiftEnd,
    TripStart,
    TripEnd,
    OdometerSample,
    Heartbeat,
    DeviceFaultReported,
)
