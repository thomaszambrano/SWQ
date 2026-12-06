// Generado por contracts/swq_contracts/codegen.py. No editar a mano.
//
// La consola consume eventos que el servidor ya validó, así que acá los tipos son
// para que el compilador impida leer un campo que no existe. La validación en sí
// vive en las pruebas, contra el esquema publicado.

export type AcknowledgeMethod = "button" | "voice" | "touch";

export type AlertChannel = "audio" | "visual" | "haptic";

export type AlertLevel = "soft" | "hard";

/**
 * Qué señales llevaron a la inferencia. Sin esto, el nivel no es auditable.
 */
export type ContributingSignal = "perclos" | "blink_duration" | "eye_closure" | "yawn_rate" | "head_nod" | "gaze_dispersion";

/**
 * Que la alerta no se pueda entregar es un hecho que hay que registrar.
 *
 * Un parlante en silencio convierte el producto en una pantalla decorativa, y sin este
 * evento no hay manera de saber que pasó.
 */
export type DeliveryFailureReason = "muted" | "volume_zero" | "hardware_fault" | "channel_unavailable";

export type DeviceFault = "camera" | "storage_full" | "thermal" | "power" | "model_load" | "imu";

/**
 * Bandas equivalentes a la escala KSS, que es el objetivo de calibración.
 *
 * La regulación europea de somnolencia define el aviso obligatorio en KSS >= 8, que
 * corresponde a SEVERE. No se usa el número de KSS directamente porque KSS es una
 * autoevaluación de nueve puntos que responde quien tiene sueño, y el detector no mide
 * eso: mide una banda.
 */
export type DrowsinessLevel = "alert" | "mild" | "moderate" | "severe";

export type EscalationReason = "no_acknowledgement" | "condition_persisted" | "condition_worsened";

export type Eye = "both" | "left" | "right";

/**
 * La familia viaja en el sobre además del tipo.
 *
 * Parece redundante y no lo es: un servidor que no conoce un tipo nuevo puede igual
 * clasificarlo y contarlo por familia, en vez de guardarlo como un blob opaco. Los
 * equipos se actualizan más rápido que el servidor.
 */
export type Family = "drowsiness" | "distraction" | "observability" | "interaction" | "operation" | "health";

export type GazeDirection = "left" | "right" | "up" | "down" | "unknown";

/**
 * Cómo se identificó el conductor al iniciar turno.
 *
 * No hay reconocimiento facial: eso metería el MVP de lleno en dato biométrico sensible
 * bajo la Ley 1581, para resolver un problema que una tarjeta resuelve.
 */
export type IdentificationMethod = "pin" | "nfc_card" | "qr" | "console_override";

export type MonitoringChangeReason = "driver_absent" | "head_turned" | "lens_occluded" | "insufficient_light" | "sunglasses" | "model_confidence_low" | "camera_error" | "recovered";

/**
 * Clasificación, no un número.
 *
 * `confidence` es una salida del modelo y es un flotante. Esto es una clasificación
 * derivada, y un enumerado evita la precisión falsa de un 0,73 que nadie sabe leer.
 */
export type MonitoringQuality = "good" | "degraded" | "poor";

/**
 * Estado de la máquina de monitoreo.
 *
 * Existe porque ausencia de detecciones no es ausencia de somnolencia. El sistema
 * anterior se quedaba callado cuando la cara salía del cuadro, y el silencio era
 * indistinguible de "todo bien".
 */
export type MonitoringState = "active" | "no_face" | "face_partial" | "camera_blocked" | "low_light" | "low_confidence" | "camera_disconnected";

export type OdometerSource = "gps" | "obd" | "manual";

/**
 * Transversal, no un tipo de evento por nivel.
 *
 * Es independiente de `confidence` y de `monitoring_quality`: un evento puede ser
 * potencialmente crítico con confianza mediana y monitoreo degradado, y las tres cosas
 * hay que poder leerlas por separado.
 */
export type Severity = "info" | "warning" | "critical";

export type ShiftEndReason = "driver_action" | "timeout" | "device_shutdown" | "console_override";

/**
 * El conductor respondió. Reemplaza al ambiguo `driver_confirmed`, que no distinguía
 * entre "confirmó que recibió" y "confirmó que estaba dormido".
 */
export interface AlertAcknowledged {
  alert_id: string;
  kind: "alert_acknowledged";
  latency_ms: number;
  method: AcknowledgeMethod;
}

/**
 * La alerta no se pudo entregar. Sin este evento, un parlante en silencio convierte
 * el producto en una pantalla decorativa y nadie se enteraría.
 */
export interface AlertDeliveryFailed {
  alert_id: string;
  channel: AlertChannel;
  kind: "alert_delivery_failed";
  reason: DeliveryFailureReason;
}

export interface AlertEscalated {
  alert_id: string;
  from_level: AlertLevel;
  kind: "alert_escalated";
  reason: EscalationReason;
  to_level: AlertLevel;
}

/**
 * Lo que el equipo decidió hacer, separado de lo que el detector vio.
 *
 * La separación parece redundante y no lo es: permite cambiar la política de alertas sin
 * invalidar el histórico, y responder "de cada diez detecciones, ¿cuántas pitaron, y
 * cuántas de esas tuvieron respuesta?". En el sistema anterior estaban fundidas.
 */
export interface AlertRaised {
  alert_id: string;
  channels: AlertChannel[];
  kind: "alert_raised";
  level: AlertLevel;
  trigger_event_id: string;
}

/**
 * El conductor no respondió. Que no responda es una señal, no una ausencia de dato:
 * es justo el caso que más importa escalar.
 */
export interface AlertTimeout {
  alert_id: string;
  kind: "alert_timeout";
  waited_ms: number;
}

export interface DeviceFaultReported {
  detail: string;
  fault: DeviceFault;
  kind: "device_fault";
  recoverable: boolean;
}

/**
 * Inferido: el modelo temporal concluyó un nivel de somnolencia.
 *
 * Es el único evento de la familia que es una conclusión y no una medición, y por eso
 * es el único que lleva `contributing_signals`: un nivel sin las señales que lo
 * produjeron no es auditable, y ahí es donde el sistema anterior se volvió opaco.
 */
export interface DrowsinessDetected {
  confidence: number;
  contributing_signals: ContributingSignal[];
  kind: "drowsiness_detected";
  level: DrowsinessLevel;
  monitoring_quality: MonitoringQuality;
  odometer_km?: number | null;
  speed_kmh?: number | null;
}

/**
 * Observado: la mirada salió de la vía durante tanto tiempo.
 */
export interface GazeOffRoad {
  confidence: number;
  direction: GazeDirection;
  duration_ms: number;
  kind: "gaze_off_road";
  monitoring_quality: MonitoringQuality;
  odometer_km?: number | null;
  speed_kmh?: number | null;
}

/**
 * El latido lleva `pending_events` a propósito.
 *
 * Es cómo el servidor sabe que un equipo tiene cola sin entregar, sin esperar a que la
 * entregue. `monitoring_state` viaja también acá para poder reconstruir el estado sin
 * depender de haber recibido todas las transiciones.
 */
export interface Heartbeat {
  battery_pct?: number | null;
  kind: "heartbeat";
  monitoring_state: MonitoringState;
  pending_events: number;
  storage_free_mb: number;
  uptime_s: number;
}

/**
 * Una transición de la máquina de monitoreo. Un solo tipo, no seis.
 *
 * Reemplaza a `no_face`, `camera_blocked`, `low_confidence`, `camera_disconnected` y a
 * los dos eventos de recuperación. Es estrictamente más informativo, porque lleva la
 * transición y no sólo el estado, y permite calcular los **kilómetros no monitoreados**
 * reproduciendo las transiciones — que es el denominador de la métrica principal.
 */
export interface MonitoringStateChanged {
  from_state: MonitoringState;
  kind: "monitoring_state_changed";
  previous_state_duration_ms: number;
  reason: MonitoringChangeReason;
  to_state: MonitoringState;
}

export interface OdometerSample {
  kind: "odometer_sample";
  odometer_km: number;
  source: OdometerSource;
}

/**
 * Observado: la proporción de tiempo con el ojo cerrado pasó el umbral.
 *
 * `window_s` y `threshold` viajan con el evento porque sin ellos el número no significa
 * nada: un PERCLOS de 0,25 en 30 segundos y uno en 300 son hechos distintos.
 */
export interface PerclosHigh {
  confidence: number;
  kind: "perclos_high";
  monitoring_quality: MonitoringQuality;
  odometer_km?: number | null;
  perclos: number;
  speed_kmh?: number | null;
  threshold: number;
  window_s: number;
}

/**
 * Observado: el párpado estuvo cerrado tanto tiempo.
 *
 * El límite inferior son 300 ms porque un parpadeo normal dura entre 100 y 150 ms. El
 * rango que importa para microsueño empieza en 800 ms, no en los 3 o 4 segundos que
 * usaba el sistema anterior: a los 3 segundos a 80 km/h el camión ya recorrió 66 metros.
 */
export interface ProlongedEyeClosure {
  closure_ms: number;
  confidence: number;
  eye?: Eye;
  kind: "prolonged_eye_closure";
  monitoring_quality: MonitoringQuality;
  odometer_km?: number | null;
  speed_kmh?: number | null;
}

export interface ShiftEnd {
  duration_s: number;
  kind: "shift_end";
  reason: ShiftEndReason;
}

/**
 * El único evento donde se afirma una identidad.
 *
 * `driver_ref` es la referencia que el conductor digitó o escaneó — un código de
 * empleado, no un nombre. El servidor la resuelve contra su tabla al ingerir. Así el
 * dato personal vive en una tabla en vez de en millones de filas.
 */
export interface ShiftStart {
  driver_ref: string;
  kind: "shift_start";
  method: IdentificationMethod;
}

/**
 * `monitored_distance_km` es el denominador de la métrica principal.
 *
 * Va en el contrato desde v1 y no se calcula después, porque es lo que evita el
 * incentivo perverso: normalizar los incidentes sobre el kilometraje total premiaría al
 * vehículo con la cámara tapada.
 */
export interface TripEnd {
  distance_km: number;
  duration_s: number;
  kind: "trip_end";
  monitored_distance_km: number;
  odometer_km?: number | null;
}

export interface TripStart {
  kind: "trip_start";
  odometer_km?: number | null;
}

/** Unión discriminada por `kind`. */
export type EventPayload =
  | AlertAcknowledged
  | AlertDeliveryFailed
  | AlertEscalated
  | AlertRaised
  | AlertTimeout
  | DeviceFaultReported
  | DrowsinessDetected
  | GazeOffRoad
  | Heartbeat
  | MonitoringStateChanged
  | OdometerSample
  | PerclosHigh
  | ProlongedEyeClosure
  | ShiftEnd
  | ShiftStart
  | TripEnd
  | TripStart;

/** Los `kind` que este contrato conoce, para el reparto en la consola. */
export const TIPOS_DE_EVENTO = [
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
] as const;

export type TipoDeEvento = (typeof TIPOS_DE_EVENTO)[number];

/**
 * Un evento completo: sobre más payload discriminado por `kind`.
 */
export interface SwqEvent {
  clock_skew_ms?: number | null;
  detector_version: string;
  device_id: string;
  episode_id?: string | null;
  event_id: string;
  family: Family;
  occurred_at: string;
  payload: EventPayload;
  received_at?: string | null;
  schema_version: "1.0";
  seq: number;
  severity: Severity;
  shift_id?: string | null;
  thresholds_version: string;
  trip_id?: string | null;
  uptime_ms: number;
}
