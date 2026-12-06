"""Los valores cerrados del contrato.

Todo enumerado aquí es parte del formato de cable: cambiar un valor es un cambio
incompatible. Agregar uno es aditivo, y el servidor guarda crudo lo que no conoce.

Los identificadores están en inglés a propósito, al contrario del resto del repositorio:
de aquí se generan tipos de TypeScript y de Kotlin que lee otra gente, y un contrato
mitad en español mitad en inglés es peor que uno consistente en cualquiera de los dos.
"""

from enum import StrEnum


class Family(StrEnum):
    """La familia viaja en el sobre además del tipo.

    Parece redundante y no lo es: un servidor que no conoce un tipo nuevo puede igual
    clasificarlo y contarlo por familia, en vez de guardarlo como un blob opaco. Los
    equipos se actualizan más rápido que el servidor.
    """

    DROWSINESS = "drowsiness"
    DISTRACTION = "distraction"
    OBSERVABILITY = "observability"
    INTERACTION = "interaction"
    OPERATION = "operation"
    HEALTH = "health"


class Severity(StrEnum):
    """Transversal, no un tipo de evento por nivel.

    Es independiente de `confidence` y de `monitoring_quality`: un evento puede ser
    potencialmente crítico con confianza mediana y monitoreo degradado, y las tres cosas
    hay que poder leerlas por separado.
    """

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class MonitoringState(StrEnum):
    """Estado de la máquina de monitoreo.

    Existe porque ausencia de detecciones no es ausencia de somnolencia. El sistema
    anterior se quedaba callado cuando la cara salía del cuadro, y el silencio era
    indistinguible de "todo bien".
    """

    ACTIVE = "active"
    NO_FACE = "no_face"
    FACE_PARTIAL = "face_partial"
    CAMERA_BLOCKED = "camera_blocked"
    LOW_LIGHT = "low_light"
    LOW_CONFIDENCE = "low_confidence"
    CAMERA_DISCONNECTED = "camera_disconnected"


class MonitoringQuality(StrEnum):
    """Clasificación, no un número.

    `confidence` es una salida del modelo y es un flotante. Esto es una clasificación
    derivada, y un enumerado evita la precisión falsa de un 0,73 que nadie sabe leer.
    """

    GOOD = "good"
    DEGRADED = "degraded"
    POOR = "poor"


class MonitoringChangeReason(StrEnum):
    DRIVER_ABSENT = "driver_absent"
    HEAD_TURNED = "head_turned"
    LENS_OCCLUDED = "lens_occluded"
    INSUFFICIENT_LIGHT = "insufficient_light"
    SUNGLASSES = "sunglasses"
    MODEL_CONFIDENCE_LOW = "model_confidence_low"
    CAMERA_ERROR = "camera_error"
    RECOVERED = "recovered"


class DrowsinessLevel(StrEnum):
    """Bandas equivalentes a la escala KSS, que es el objetivo de calibración.

    La regulación europea de somnolencia define el aviso obligatorio en KSS >= 8, que
    corresponde a SEVERE. No se usa el número de KSS directamente porque KSS es una
    autoevaluación de nueve puntos que responde quien tiene sueño, y el detector no mide
    eso: mide una banda.
    """

    ALERT = "alert"  # KSS 1-3
    MILD = "mild"  # KSS 4-5
    MODERATE = "moderate"  # KSS 6-7
    SEVERE = "severe"  # KSS 8-9


class ContributingSignal(StrEnum):
    """Qué señales llevaron a la inferencia. Sin esto, el nivel no es auditable."""

    PERCLOS = "perclos"
    BLINK_DURATION = "blink_duration"
    EYE_CLOSURE = "eye_closure"
    YAWN_RATE = "yawn_rate"
    HEAD_NOD = "head_nod"
    GAZE_DISPERSION = "gaze_dispersion"


class Eye(StrEnum):
    BOTH = "both"
    LEFT = "left"
    RIGHT = "right"


class GazeDirection(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    UP = "up"
    DOWN = "down"
    UNKNOWN = "unknown"


class AlertChannel(StrEnum):
    AUDIO = "audio"
    VISUAL = "visual"
    HAPTIC = "haptic"


class AlertLevel(StrEnum):
    SOFT = "soft"
    HARD = "hard"


class AcknowledgeMethod(StrEnum):
    BUTTON = "button"
    VOICE = "voice"
    TOUCH = "touch"


class DeliveryFailureReason(StrEnum):
    """Que la alerta no se pueda entregar es un hecho que hay que registrar.

    Un parlante en silencio convierte el producto en una pantalla decorativa, y sin este
    evento no hay manera de saber que pasó.
    """

    MUTED = "muted"
    VOLUME_ZERO = "volume_zero"
    HARDWARE_FAULT = "hardware_fault"
    CHANNEL_UNAVAILABLE = "channel_unavailable"


class EscalationReason(StrEnum):
    NO_ACKNOWLEDGEMENT = "no_acknowledgement"
    CONDITION_PERSISTED = "condition_persisted"
    CONDITION_WORSENED = "condition_worsened"


class IdentificationMethod(StrEnum):
    """Cómo se identificó el conductor al iniciar turno.

    No hay reconocimiento facial: eso metería el MVP de lleno en dato biométrico sensible
    bajo la Ley 1581, para resolver un problema que una tarjeta resuelve.
    """

    PIN = "pin"
    NFC_CARD = "nfc_card"
    QR = "qr"
    CONSOLE_OVERRIDE = "console_override"


class ShiftEndReason(StrEnum):
    DRIVER_ACTION = "driver_action"
    TIMEOUT = "timeout"
    DEVICE_SHUTDOWN = "device_shutdown"
    CONSOLE_OVERRIDE = "console_override"


class OdometerSource(StrEnum):
    GPS = "gps"
    OBD = "obd"
    MANUAL = "manual"


class DeviceFault(StrEnum):
    CAMERA = "camera"
    STORAGE_FULL = "storage_full"
    THERMAL = "thermal"
    POWER = "power"
    MODEL_LOAD = "model_load"
    IMU = "imu"
