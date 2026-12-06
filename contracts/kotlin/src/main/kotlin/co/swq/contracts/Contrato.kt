// Generado por contracts/swq_contracts/codegen.py. No editar a mano.
//
// El equipo produce eventos, así que acá lo que importa es que lo que serialice sea
// exactamente lo que el servidor espera. Las reglas que cruzan campos no están: las
// garantiza el detector al construir el evento, y el servidor al recibirlo.

package co.swq.contracts

import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonClassDiscriminator

@Serializable
enum class AcknowledgeMethod {
    @SerialName("button") BUTTON,
    @SerialName("voice") VOICE,
    @SerialName("touch") TOUCH,
}

@Serializable
enum class AlertChannel {
    @SerialName("audio") AUDIO,
    @SerialName("visual") VISUAL,
    @SerialName("haptic") HAPTIC,
}

@Serializable
enum class AlertLevel {
    @SerialName("soft") SOFT,
    @SerialName("hard") HARD,
}

/**
 * Qué señales llevaron a la inferencia. Sin esto, el nivel no es auditable.
 */
@Serializable
enum class ContributingSignal {
    @SerialName("perclos") PERCLOS,
    @SerialName("blink_duration") BLINK_DURATION,
    @SerialName("eye_closure") EYE_CLOSURE,
    @SerialName("yawn_rate") YAWN_RATE,
    @SerialName("head_nod") HEAD_NOD,
    @SerialName("gaze_dispersion") GAZE_DISPERSION,
}

/**
 * Que la alerta no se pueda entregar es un hecho que hay que registrar.
 *
 * Un parlante en silencio convierte el producto en una pantalla decorativa, y sin este
 * evento no hay manera de saber que pasó.
 */
@Serializable
enum class DeliveryFailureReason {
    @SerialName("muted") MUTED,
    @SerialName("volume_zero") VOLUME_ZERO,
    @SerialName("hardware_fault") HARDWARE_FAULT,
    @SerialName("channel_unavailable") CHANNEL_UNAVAILABLE,
}

@Serializable
enum class DeviceFault {
    @SerialName("camera") CAMERA,
    @SerialName("storage_full") STORAGE_FULL,
    @SerialName("thermal") THERMAL,
    @SerialName("power") POWER,
    @SerialName("model_load") MODEL_LOAD,
    @SerialName("imu") IMU,
}

/**
 * Bandas equivalentes a la escala KSS, que es el objetivo de calibración.
 *
 * La regulación europea de somnolencia define el aviso obligatorio en KSS >= 8, que
 * corresponde a SEVERE. No se usa el número de KSS directamente porque KSS es una
 * autoevaluación de nueve puntos que responde quien tiene sueño, y el detector no mide
 * eso: mide una banda.
 */
@Serializable
enum class DrowsinessLevel {
    @SerialName("alert") ALERT,
    @SerialName("mild") MILD,
    @SerialName("moderate") MODERATE,
    @SerialName("severe") SEVERE,
}

@Serializable
enum class EscalationReason {
    @SerialName("no_acknowledgement") NO_ACKNOWLEDGEMENT,
    @SerialName("condition_persisted") CONDITION_PERSISTED,
    @SerialName("condition_worsened") CONDITION_WORSENED,
}

@Serializable
enum class Eye {
    @SerialName("both") BOTH,
    @SerialName("left") LEFT,
    @SerialName("right") RIGHT,
}

/**
 * La familia viaja en el sobre además del tipo.
 *
 * Parece redundante y no lo es: un servidor que no conoce un tipo nuevo puede igual
 * clasificarlo y contarlo por familia, en vez de guardarlo como un blob opaco. Los
 * equipos se actualizan más rápido que el servidor.
 */
@Serializable
enum class Family {
    @SerialName("drowsiness") DROWSINESS,
    @SerialName("distraction") DISTRACTION,
    @SerialName("observability") OBSERVABILITY,
    @SerialName("interaction") INTERACTION,
    @SerialName("operation") OPERATION,
    @SerialName("health") HEALTH,
}

@Serializable
enum class GazeDirection {
    @SerialName("left") LEFT,
    @SerialName("right") RIGHT,
    @SerialName("up") UP,
    @SerialName("down") DOWN,
    @SerialName("unknown") UNKNOWN,
}

/**
 * Cómo se identificó el conductor al iniciar turno.
 *
 * No hay reconocimiento facial: eso metería el MVP de lleno en dato biométrico sensible
 * bajo la Ley 1581, para resolver un problema que una tarjeta resuelve.
 */
@Serializable
enum class IdentificationMethod {
    @SerialName("pin") PIN,
    @SerialName("nfc_card") NFC_CARD,
    @SerialName("qr") QR,
    @SerialName("console_override") CONSOLE_OVERRIDE,
}

@Serializable
enum class MonitoringChangeReason {
    @SerialName("driver_absent") DRIVER_ABSENT,
    @SerialName("head_turned") HEAD_TURNED,
    @SerialName("lens_occluded") LENS_OCCLUDED,
    @SerialName("insufficient_light") INSUFFICIENT_LIGHT,
    @SerialName("sunglasses") SUNGLASSES,
    @SerialName("model_confidence_low") MODEL_CONFIDENCE_LOW,
    @SerialName("camera_error") CAMERA_ERROR,
    @SerialName("recovered") RECOVERED,
}

/**
 * Clasificación, no un número.
 *
 * `confidence` es una salida del modelo y es un flotante. Esto es una clasificación
 * derivada, y un enumerado evita la precisión falsa de un 0,73 que nadie sabe leer.
 */
@Serializable
enum class MonitoringQuality {
    @SerialName("good") GOOD,
    @SerialName("degraded") DEGRADED,
    @SerialName("poor") POOR,
}

/**
 * Estado de la máquina de monitoreo.
 *
 * Existe porque ausencia de detecciones no es ausencia de somnolencia. El sistema
 * anterior se quedaba callado cuando la cara salía del cuadro, y el silencio era
 * indistinguible de "todo bien".
 */
@Serializable
enum class MonitoringState {
    @SerialName("active") ACTIVE,
    @SerialName("no_face") NO_FACE,
    @SerialName("face_partial") FACE_PARTIAL,
    @SerialName("camera_blocked") CAMERA_BLOCKED,
    @SerialName("low_light") LOW_LIGHT,
    @SerialName("low_confidence") LOW_CONFIDENCE,
    @SerialName("camera_disconnected") CAMERA_DISCONNECTED,
}

@Serializable
enum class OdometerSource {
    @SerialName("gps") GPS,
    @SerialName("obd") OBD,
    @SerialName("manual") MANUAL,
}

/**
 * Transversal, no un tipo de evento por nivel.
 *
 * Es independiente de `confidence` y de `monitoring_quality`: un evento puede ser
 * potencialmente crítico con confianza mediana y monitoreo degradado, y las tres cosas
 * hay que poder leerlas por separado.
 */
@Serializable
enum class Severity {
    @SerialName("info") INFO,
    @SerialName("warning") WARNING,
    @SerialName("critical") CRITICAL,
}

@Serializable
enum class ShiftEndReason {
    @SerialName("driver_action") DRIVER_ACTION,
    @SerialName("timeout") TIMEOUT,
    @SerialName("device_shutdown") DEVICE_SHUTDOWN,
    @SerialName("console_override") CONSOLE_OVERRIDE,
}

/** Unión discriminada por `kind`, que es el campo que kotlinx escribe y lee solo. */
@OptIn(ExperimentalSerializationApi::class)
@Serializable
@JsonClassDiscriminator("kind")
sealed interface Payload

/**
 * El conductor respondió. Reemplaza al ambiguo `driver_confirmed`, que no distinguía
 * entre "confirmó que recibió" y "confirmó que estaba dormido".
 */
@Serializable
@SerialName("alert_acknowledged")
data class AlertAcknowledged(
    @SerialName("alert_id")
    val alertId: String,
    @SerialName("latency_ms")
    val latencyMs: Long,
    @SerialName("method")
    val method: AcknowledgeMethod,
) : Payload

/**
 * La alerta no se pudo entregar. Sin este evento, un parlante en silencio convierte
 * el producto en una pantalla decorativa y nadie se enteraría.
 */
@Serializable
@SerialName("alert_delivery_failed")
data class AlertDeliveryFailed(
    @SerialName("alert_id")
    val alertId: String,
    @SerialName("channel")
    val channel: AlertChannel,
    @SerialName("reason")
    val reason: DeliveryFailureReason,
) : Payload

@Serializable
@SerialName("alert_escalated")
data class AlertEscalated(
    @SerialName("alert_id")
    val alertId: String,
    @SerialName("from_level")
    val fromLevel: AlertLevel,
    @SerialName("reason")
    val reason: EscalationReason,
    @SerialName("to_level")
    val toLevel: AlertLevel,
) : Payload

/**
 * Lo que el equipo decidió hacer, separado de lo que el detector vio.
 *
 * La separación parece redundante y no lo es: permite cambiar la política de alertas sin
 * invalidar el histórico, y responder "de cada diez detecciones, ¿cuántas pitaron, y
 * cuántas de esas tuvieron respuesta?". En el sistema anterior estaban fundidas.
 */
@Serializable
@SerialName("alert_raised")
data class AlertRaised(
    @SerialName("alert_id")
    val alertId: String,
    @SerialName("channels")
    val channels: List<AlertChannel>,
    @SerialName("level")
    val level: AlertLevel,
    @SerialName("trigger_event_id")
    val triggerEventId: String,
) : Payload

/**
 * El conductor no respondió. Que no responda es una señal, no una ausencia de dato:
 * es justo el caso que más importa escalar.
 */
@Serializable
@SerialName("alert_timeout")
data class AlertTimeout(
    @SerialName("alert_id")
    val alertId: String,
    @SerialName("waited_ms")
    val waitedMs: Long,
) : Payload

@Serializable
@SerialName("device_fault")
data class DeviceFaultReported(
    @SerialName("detail")
    val detail: String,
    @SerialName("fault")
    val fault: DeviceFault,
    @SerialName("recoverable")
    val recoverable: Boolean,
) : Payload

/**
 * Inferido: el modelo temporal concluyó un nivel de somnolencia.
 *
 * Es el único evento de la familia que es una conclusión y no una medición, y por eso
 * es el único que lleva `contributing_signals`: un nivel sin las señales que lo
 * produjeron no es auditable, y ahí es donde el sistema anterior se volvió opaco.
 */
@Serializable
@SerialName("drowsiness_detected")
data class DrowsinessDetected(
    @SerialName("confidence")
    val confidence: Double,
    @SerialName("contributing_signals")
    val contributingSignals: List<ContributingSignal>,
    @SerialName("level")
    val level: DrowsinessLevel,
    @SerialName("monitoring_quality")
    val monitoringQuality: MonitoringQuality,
    @SerialName("odometer_km")
    val odometerKm: Double? = null,
    @SerialName("speed_kmh")
    val speedKmh: Double? = null,
) : Payload

/**
 * Observado: la mirada salió de la vía durante tanto tiempo.
 */
@Serializable
@SerialName("gaze_off_road")
data class GazeOffRoad(
    @SerialName("confidence")
    val confidence: Double,
    @SerialName("direction")
    val direction: GazeDirection,
    @SerialName("duration_ms")
    val durationMs: Int,
    @SerialName("monitoring_quality")
    val monitoringQuality: MonitoringQuality,
    @SerialName("odometer_km")
    val odometerKm: Double? = null,
    @SerialName("speed_kmh")
    val speedKmh: Double? = null,
) : Payload

/**
 * El latido lleva `pending_events` a propósito.
 *
 * Es cómo el servidor sabe que un equipo tiene cola sin entregar, sin esperar a que la
 * entregue. `monitoring_state` viaja también acá para poder reconstruir el estado sin
 * depender de haber recibido todas las transiciones.
 */
@Serializable
@SerialName("heartbeat")
data class Heartbeat(
    @SerialName("battery_pct")
    val batteryPct: Int? = null,
    @SerialName("monitoring_state")
    val monitoringState: MonitoringState,
    @SerialName("pending_events")
    val pendingEvents: Long,
    @SerialName("storage_free_mb")
    val storageFreeMb: Long,
    @SerialName("uptime_s")
    val uptimeS: Long,
) : Payload

/**
 * Una transición de la máquina de monitoreo. Un solo tipo, no seis.
 *
 * Reemplaza a `no_face`, `camera_blocked`, `low_confidence`, `camera_disconnected` y a
 * los dos eventos de recuperación. Es estrictamente más informativo, porque lleva la
 * transición y no sólo el estado, y permite calcular los **kilómetros no monitoreados**
 * reproduciendo las transiciones — que es el denominador de la métrica principal.
 */
@Serializable
@SerialName("monitoring_state_changed")
data class MonitoringStateChanged(
    @SerialName("from_state")
    val fromState: MonitoringState,
    @SerialName("previous_state_duration_ms")
    val previousStateDurationMs: Long,
    @SerialName("reason")
    val reason: MonitoringChangeReason,
    @SerialName("to_state")
    val toState: MonitoringState,
) : Payload

@Serializable
@SerialName("odometer_sample")
data class OdometerSample(
    @SerialName("odometer_km")
    val odometerKm: Double,
    @SerialName("source")
    val source: OdometerSource,
) : Payload

/**
 * Observado: la proporción de tiempo con el ojo cerrado pasó el umbral.
 *
 * `window_s` y `threshold` viajan con el evento porque sin ellos el número no significa
 * nada: un PERCLOS de 0,25 en 30 segundos y uno en 300 son hechos distintos.
 */
@Serializable
@SerialName("perclos_high")
data class PerclosHigh(
    @SerialName("confidence")
    val confidence: Double,
    @SerialName("monitoring_quality")
    val monitoringQuality: MonitoringQuality,
    @SerialName("odometer_km")
    val odometerKm: Double? = null,
    @SerialName("perclos")
    val perclos: Double,
    @SerialName("speed_kmh")
    val speedKmh: Double? = null,
    @SerialName("threshold")
    val threshold: Double,
    @SerialName("window_s")
    val windowS: Int,
) : Payload

/**
 * Observado: el párpado estuvo cerrado tanto tiempo.
 *
 * El límite inferior son 300 ms porque un parpadeo normal dura entre 100 y 150 ms. El
 * rango que importa para microsueño empieza en 800 ms, no en los 3 o 4 segundos que
 * usaba el sistema anterior: a los 3 segundos a 80 km/h el camión ya recorrió 66 metros.
 */
@Serializable
@SerialName("prolonged_eye_closure")
data class ProlongedEyeClosure(
    @SerialName("closure_ms")
    val closureMs: Int,
    @SerialName("confidence")
    val confidence: Double,
    @SerialName("eye")
    val eye: Eye? = null,
    @SerialName("monitoring_quality")
    val monitoringQuality: MonitoringQuality,
    @SerialName("odometer_km")
    val odometerKm: Double? = null,
    @SerialName("speed_kmh")
    val speedKmh: Double? = null,
) : Payload

@Serializable
@SerialName("shift_end")
data class ShiftEnd(
    @SerialName("duration_s")
    val durationS: Long,
    @SerialName("reason")
    val reason: ShiftEndReason,
) : Payload

/**
 * El único evento donde se afirma una identidad.
 *
 * `driver_ref` es la referencia que el conductor digitó o escaneó — un código de
 * empleado, no un nombre. El servidor la resuelve contra su tabla al ingerir. Así el
 * dato personal vive en una tabla en vez de en millones de filas.
 */
@Serializable
@SerialName("shift_start")
data class ShiftStart(
    @SerialName("driver_ref")
    val driverRef: String,
    @SerialName("method")
    val method: IdentificationMethod,
) : Payload

/**
 * `monitored_distance_km` es el denominador de la métrica principal.
 *
 * Va en el contrato desde v1 y no se calcula después, porque es lo que evita el
 * incentivo perverso: normalizar los incidentes sobre el kilometraje total premiaría al
 * vehículo con la cámara tapada.
 */
@Serializable
@SerialName("trip_end")
data class TripEnd(
    @SerialName("distance_km")
    val distanceKm: Double,
    @SerialName("duration_s")
    val durationS: Long,
    @SerialName("monitored_distance_km")
    val monitoredDistanceKm: Double,
    @SerialName("odometer_km")
    val odometerKm: Double? = null,
) : Payload

@Serializable
@SerialName("trip_start")
data class TripStart(
    @SerialName("odometer_km")
    val odometerKm: Double? = null,
) : Payload

/** Los `kind` que este contrato conoce. */
val TIPOS_DE_EVENTO: List<String> = listOf(
    "alert_acknowledged",
    "alert_delivery_failed",
    "alert_escalated",
    "alert_raised",
    "alert_timeout",
    "device_fault",
    "drowsiness_detected",
    "gaze_off_road",
    "heartbeat",
    "monitoring_state_changed",
    "odometer_sample",
    "perclos_high",
    "prolonged_eye_closure",
    "shift_end",
    "shift_start",
    "trip_end",
    "trip_start",
)

/**
 * Un evento completo: sobre más payload discriminado por `kind`.
 */
@Serializable
data class SwqEvent(
    @SerialName("clock_skew_ms")
    val clockSkewMs: Long? = null,
    @SerialName("detector_version")
    val detectorVersion: String,
    @SerialName("device_id")
    val deviceId: String,
    @SerialName("episode_id")
    val episodeId: String? = null,
    @SerialName("event_id")
    val eventId: String,
    @SerialName("family")
    val family: Family,
    @SerialName("occurred_at")
    val occurredAt: String,
    @SerialName("payload")
    val payload: Payload,
    @SerialName("received_at")
    val receivedAt: String? = null,
    @SerialName("schema_version")
    val schemaVersion: String = "1.0",
    @SerialName("seq")
    val seq: Long,
    @SerialName("severity")
    val severity: Severity,
    @SerialName("shift_id")
    val shiftId: String? = null,
    @SerialName("thresholds_version")
    val thresholdsVersion: String,
    @SerialName("trip_id")
    val tripId: String? = null,
    @SerialName("uptime_ms")
    val uptimeMs: Long,
)
