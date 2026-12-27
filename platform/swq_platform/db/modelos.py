"""Las tablas.

Tres decisiones de forma que conviene leer antes del código, porque explican casi todo lo
demás (y están en el ADR 023):

1. **El sobre va en columnas; el payload va en `jsonb`.** Diecisiete tipos de evento con
   campos distintos en una sola tabla de columnas tipadas daría una tabla de cincuenta
   columnas nulas en dieciséis de diecisiete filas. Lo que la consola filtra se promueve a
   **columnas generadas** a partir del `jsonb`, así que no pueden desincronizarse del
   payload: Postgres las recalcula, nadie las escribe.
2. **`events` no está particionada.** Una tabla particionada en Postgres no puede tener una
   llave única que no incluya la columna de partición, y la idempotencia de la ingesta
   depende de que `event_id` sea único **globalmente**. Entre partir por fecha y poder
   recibir el mismo evento diez veces y guardarlo una, gana la segunda.
3. **El tipo de evento es una llave foránea a una tabla sembrada desde el contrato**, no un
   enum de Postgres. Un enum nuevo exige `alter type` y no se puede probar que el esquema y
   el contrato digan lo mismo; una tabla sí, y hay una prueba de totalidad que lo comprueba.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from swq_contracts import DEVICE_ID_PATTERN, Family, MonitoringState, Severity

from .base import Modelo, columna_creado_en
from .enums import AccionDeCaso, CodigoDeResolucion, EstadoDeCaso, TemaDeOutbox


def _en(columna: str, valores: type[Any], nombre: str) -> CheckConstraint:
    """Un check que enumera los valores de un enum del contrato, generado desde el enum.

    Escrito a mano se desincroniza el día que el contrato gane un valor. Generado así, la
    prueba que compara el esquema declarado con la base migrada lo detecta como una
    diferencia y la migración que falta se vuelve obligatoria.
    """
    lista = ", ".join(f"'{v}'" for v in sorted(str(m) for m in valores))
    return CheckConstraint(f"{columna} in ({lista})", name=nombre)


class Vehiculo(Modelo):
    __tablename__ = "vehicles"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    plate: Mapped[str] = mapped_column(String(16), unique=True)
    label: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = columna_creado_en()


class Equipo(Modelo):
    """El equipo de la cabina. La llave es el `device_id` del contrato y no un serial
    interno, porque es lo que viaja en cada sobre y lo que afirma la credencial."""

    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint(f"device_id ~ '{DEVICE_ID_PATTERN}'", name="forma_del_contrato"),
    )

    device_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    vehicle_id: Mapped[UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    label: Mapped[str | None] = mapped_column(String(80))
    enrolled_at: Mapped[datetime | None] = mapped_column()
    revoked_at: Mapped[datetime | None] = mapped_column()
    """Un equipo revocado sigue existiendo: sus eventos pasados no se borran, pero no
    puede ingerir más. Borrar la fila dejaría eventos huérfanos, que es exactamente la
    evidencia que alguien va a pedir."""
    created_at: Mapped[datetime] = columna_creado_en()


class CredencialDeEquipo(Modelo):
    """El secreto de larga vida de un equipo, en tabla aparte de `devices` a propósito.

    Aparte porque la consola tiene `select` sobre `devices` —necesita listar la flota— y no
    puede tenerlo sobre esto. Un hash de scrypt no es un secreto en claro, pero es material
    con el que alguien puede trabajar sin prisa y fuera de línea, y no hay ninguna pantalla
    de la consola que lo necesite. Sin esta tabla no hay nada que conceder, y por eso esta
    tabla no aparece en los permisos de la consola ni con `select`.

    `secret_hash` guarda el algoritmo y sus parámetros adentro, no sólo el digest: el día
    que haya que endurecer scrypt, las credenciales viejas tienen que seguir verificándose
    con los parámetros con que se crearon, o el endurecimiento saca de línea a la flota
    entera.
    """

    __tablename__ = "device_credentials"

    device_id: Mapped[str] = mapped_column(ForeignKey("devices.device_id"), primary_key=True)
    secret_hash: Mapped[str] = mapped_column(Text)
    """`scrypt$n$r$p$<salt en base64>$<digest en base64>`."""
    created_at: Mapped[datetime] = columna_creado_en()
    rotated_at: Mapped[datetime | None] = mapped_column()
    """Cuándo se reemplazó el secreto. Una fila por equipo: rotar sobrescribe, y lo que
    queda es la fecha. El histórico de secretos no sirve de nada y guardarlo multiplica
    por diez lo que se pierde en una fuga."""


class TokenDeEquipo(Modelo):
    """Un token de vida corta, guardado como hash y verificado contra la base (ADR 027).

    La llave es el hash y no un serial: la consulta de cada petición es exactamente
    «¿existe esta fila?», y con el hash como llave primaria eso es una búsqueda por índice
    único sin tabla intermedia.

    Se guarda el hash y no el token por la misma razón que con una contraseña: un volcado
    de esta tabla —un respaldo mal guardado, un `select` en una consola de soporte— daría
    tokens usables hasta que expiren. SHA-256 sin sal alcanza acá y scrypt no: el token son
    32 bytes aleatorios, así que no hay diccionario que probar, y el costo de scrypt se
    pagaría en **cada** petición de ingesta en vez de una vez por hora.
    """

    __tablename__ = "device_tokens"
    __table_args__ = (Index("ix_device_tokens_expiran", "expires_at"),)

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.device_id"), index=True)
    issued_at: Mapped[datetime] = columna_creado_en()
    expires_at: Mapped[datetime] = mapped_column()
    """No hay columna de revocación, y es una decisión: revocar un equipo es poner
    `devices.revoked_at`, y la comprobación de cada petición lee las dos tablas, así que un
    equipo revocado deja de entrar de inmediato sin tener que ir a buscar sus tokens. Las
    filas vencidas las barre un trabajo de limpieza; mientras no se barran, no sirven."""


class Operador(Modelo):
    """Quién atiende los casos. Es la fila que le faltaba a `cases.assigned_to`.

    Hasta hoy `assigned_to` era un `varchar(80)` suelto: un caso se podía asignar a
    «despachador@flota», a «Juan», o a una cadena vacía de ochenta espacios, y las tres
    cosas eran igual de válidas para la base. Con esta tabla y la llave foránea, asignar un
    caso a alguien que no existe deja de ser posible, que es la mitad del criterio de
    salida de la fase 3 —un caso no puede quedar asignado a dos personas ni a ninguna— y es
    la misma postura del ADR 024: lo que no se puede escribir mal no hay que corregirlo
    después.

    `operator_id` es el nombre con el que entra, no un serial: es lo que queda escrito en la
    auditoría de cada caso, y una auditoría que dice `7` en vez de `tosorio` necesita un
    `join` para significar algo. Ochenta caracteres porque son los que ya tenían
    `cases.assigned_to` y `case_activities.actor`, así que la llave foránea entra sin
    reescribir dos columnas.

    No hay columna de rol, y es deliberado. «Autenticado» no es «autorizado para ver esta
    flota» (ADR 033), pero un rol que nadie consulta no autoriza nada: es una columna que
    da la sensación de que la pregunta está resuelta. La autorización llega cuando haya una
    segunda flota, y ese día es una decisión con su propio ADR.
    """

    __tablename__ = "operators"
    __table_args__ = (UniqueConstraint("email", name="uq_operators_email"),)

    operator_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    email: Mapped[str | None] = mapped_column(String(200))
    """Opcional, y único cuando está. Hoy no se usa para entrar —se entra con
    `operator_id`— y existe para poder avisarle a alguien. El día que se entre con el
    correo, cambiar la llave de autenticación sin cambiar la llave de la auditoría es
    exactamente lo que esta separación permite."""
    revoked_at: Mapped[datetime | None] = mapped_column()
    """Se revoca, no se borra, por la misma razón que un equipo: sus filas de auditoría son
    la evidencia de quién atendió qué, y borrar la fila las dejaría apuntando al vacío."""
    created_at: Mapped[datetime] = columna_creado_en()


class CredencialDeOperador(Modelo):
    """La contraseña del operador, en tabla aparte igual que la del equipo.

    Aparte por la misma razón de la credencial del equipo y por una más. La razón de
    siempre: un `select *` sobre la tabla de personas nunca debe devolver un hash, y
    Postgres concede `select` por tabla, no por columna, sin obligar a enumerar columnas en
    cada consulta. La razón nueva: hoy el mismo rol lee las dos tablas —la consola es la
    que verifica la contraseña—, y la separación es lo que permite mover el login a su
    propio rol el día que haga falta, sin tocar ninguna pantalla.

    La diferencia con `device_credentials` no está en la forma sino en lo que guarda: el
    secreto de un equipo son 256 bits aleatorios y éste lo eligió una persona. Contra una
    contraseña sí hay diccionario que probar, y por eso esta tabla tiene dos columnas que
    la del equipo no necesita.
    """

    __tablename__ = "operator_credentials"

    operator_id: Mapped[str] = mapped_column(ForeignKey("operators.operator_id"), primary_key=True)
    secret_hash: Mapped[str] = mapped_column(Text)
    """`scrypt$n$r$p$<sal en base64>$<digest en base64>`, con los parámetros adentro, por lo
    mismo que en `device_credentials`: endurecer scrypt no puede sacar de línea a nadie."""
    failed_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    """Intentos fallidos seguidos. Se reinicia al entrar bien."""
    locked_until: Mapped[datetime | None] = mapped_column()
    """Hasta cuándo no se acepta esta credencial, aunque la contraseña sea la correcta.

    Es la única defensa real contra adivinar: scrypt encarece cada intento, pero no detiene
    a quien tiene tiempo. Se bloquea la credencial y no la dirección de origen porque la
    dirección se cambia y el operador no, y se libera sola en vez de quedar en manos de un
    administrador: a las tres de la mañana no hay administrador, y un bloqueo que no se
    libera solo es el atacante consiguiendo lo mismo que buscaba."""
    created_at: Mapped[datetime] = columna_creado_en()
    rotated_at: Mapped[datetime | None] = mapped_column()


class SesionDeOperador(Modelo):
    """La sesión de la consola: un token opaco verificado contra la base (ADR 027).

    Es la misma pieza que `device_tokens` y por las mismas razones —se guarda el hash, la
    llave es el hash, SHA-256 alcanza porque el token son 32 bytes aleatorios—, con dos
    diferencias que salen de que del otro lado hay una persona y no un camión:

    - **Dura un turno y no una hora.** Un equipo sin nadie en la cabina pide otro token solo;
      una operadora a la que la sesión se le vence a las tres de la mañana tiene que volver
      a escribir la contraseña mientras mira una cola de casos críticos.
    - **Se puede cerrar.** `device_tokens` no tiene columna de revocación porque revocar un
      equipo es revocar el equipo entero; acá cerrar sesión es una cosa que una persona hace
      en una máquina compartida, y tiene que poder hacerla sin que la revoquen a ella.
    """

    __tablename__ = "operator_sessions"
    __table_args__ = (Index("ix_operator_sessions_expiran", "expires_at"),)

    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    operator_id: Mapped[str] = mapped_column(ForeignKey("operators.operator_id"), index=True)
    issued_at: Mapped[datetime] = columna_creado_en()
    expires_at: Mapped[datetime] = mapped_column()
    revoked_at: Mapped[datetime | None] = mapped_column()
    """Cuándo se cerró sesión. Las filas vencidas o cerradas las barre un trabajo de
    limpieza; mientras no se barran, no sirven para hablar."""


class Conductor(Modelo):
    """El dato personal vive acá y no en millones de filas de eventos (ADR 014).

    `external_ref` es el código de empleado que el conductor digita o escanea al abrir
    turno: lo que `shift_start.driver_ref` trae. El nombre es opcional porque el sistema
    funciona sin él, y un sistema de seguridad vial que exige el nombre para operar acaba
    guardándolo donde no debe.
    """

    __tablename__ = "drivers"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    external_ref: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = columna_creado_en()


class Turno(Modelo):
    """El turno: quién maneja y desde cuándo. Su `id` lo genera el equipo y viaja en el
    sobre de cada evento, que es cómo el servidor atribuye sin que el equipo mande
    `driver_id` en cada fila (ADR 014)."""

    __tablename__ = "shifts"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.device_id"), index=True)
    driver_id: Mapped[UUID | None] = mapped_column(ForeignKey("drivers.id"), index=True)
    """Nulo si `driver_ref` no resolvió contra ningún conductor. El turno existe igual: un
    conductor desconocido es un problema de datos maestros, no una razón para tirar los
    eventos de ocho horas de ruta."""
    driver_ref: Mapped[str | None] = mapped_column(String(64))
    identification_method: Mapped[str | None] = mapped_column(String(24))
    started_at: Mapped[datetime] = mapped_column(index=True)
    ended_at: Mapped[datetime | None] = mapped_column()
    end_reason: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = columna_creado_en()


class Viaje(Modelo):
    """`monitored_distance_km` es el denominador de la métrica principal y por eso está
    acá y no se calcula después: normalizar sobre el kilometraje total premiaría al
    vehículo con la cámara tapada (ADR 016)."""

    __tablename__ = "trips"
    __table_args__ = (
        CheckConstraint(
            "monitored_distance_km is null or distance_km is null "
            "or monitored_distance_km <= distance_km",
            name="lo_monitoreado_cabe_en_lo_recorrido",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    shift_id: Mapped[UUID] = mapped_column(ForeignKey("shifts.id"), index=True)
    started_at: Mapped[datetime] = mapped_column(index=True)
    ended_at: Mapped[datetime | None] = mapped_column()
    distance_km: Mapped[float | None] = mapped_column(Float)
    monitored_distance_km: Mapped[float | None] = mapped_column(Float)
    duration_s: Mapped[int | None] = mapped_column(Integer)
    odometer_start_km: Mapped[float | None] = mapped_column(Float)
    odometer_end_km: Mapped[float | None] = mapped_column(Float)
    created_at: Mapped[datetime] = columna_creado_en()


class TipoDeEvento(Modelo):
    """Los tipos del contrato, sembrados por la migración desde `swq_contracts`.

    Una tabla y no un enum de Postgres por dos razones. La primera es operativa: agregar un
    valor a un enum es `alter type`, que no siempre va dentro de una transacción. La
    segunda es la que importa: una tabla se puede **comparar** con el contrato en una
    prueba, y un enum no sin parsear el catálogo.

    La llave compuesta `(kind, family)` existe para que la llave foránea de `events` sea
    compuesta también: así una familia que no corresponde al tipo es imposible en la base,
    igual que el contrato ya la hace imposible en el sobre.
    """

    __tablename__ = "event_kinds"
    __table_args__ = (
        UniqueConstraint("kind", "family"),
        _en("family", Family, "familia_del_contrato"),
    )

    kind: Mapped[str] = mapped_column(String(40), primary_key=True)
    family: Mapped[str] = mapped_column(String(20))
    is_detection: Mapped[bool] = mapped_column(Boolean)
    """Cierto sólo para los que afirman algo sobre el conductor. Los de observabilidad,
    interacción, operación y salud describen al equipo o al turno, y contarlos como
    detecciones es cómo se infla una tasa sin mentir en ningún número."""
    created_at: Mapped[datetime] = columna_creado_en()


class Evento(Modelo):
    """Append-only. Nunca se actualiza y nunca se borra, y hay un trigger que lo impide
    además de los grants, porque un `update` accidental sobre evidencia no se deshace."""

    __tablename__ = "events"
    __table_args__ = (
        UniqueConstraint("device_id", "seq"),
        ForeignKeyConstraint(
            ["kind", "family"],
            ["event_kinds.kind", "event_kinds.family"],
            name="fk_events_kind_family",
        ),
        _en("severity", Severity, "severidad_del_contrato"),
        CheckConstraint("payload ->> 'kind' = kind", name="el_payload_declara_su_tipo"),
        CheckConstraint("jsonb_typeof(payload) = 'object'", name="el_payload_es_un_objeto"),
        Index("ix_events_device_occurred", "device_id", "occurred_at"),
        Index("ix_events_shift_occurred", "shift_id", "occurred_at"),
    )

    event_id: Mapped[UUID] = mapped_column(primary_key=True)
    """UUIDv7 del equipo, y la llave de idempotencia. Única globalmente, que es la razón
    por la que esta tabla no está particionada."""

    device_id: Mapped[str] = mapped_column(ForeignKey("devices.device_id"))
    """Sale de la credencial, nunca del cuerpo del request. El `device_id` del sobre se
    compara contra esto y una discrepancia se audita; es la postura del backend anterior
    (atribución por el `sub` del token y no por el payload), que acá se conserva."""

    seq: Mapped[int] = mapped_column(BigInteger)
    """Secuencia monótona del equipo. El único único por `(device_id, seq)` es lo que
    convierte un hueco en evidencia de pérdida en vez de en nada."""

    schema_version: Mapped[str] = mapped_column(String(8))
    occurred_at: Mapped[datetime] = mapped_column()
    uptime_ms: Mapped[int] = mapped_column(BigInteger)
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())
    clock_skew_ms: Mapped[int | None] = mapped_column(BigInteger)
    """Se calcula al ingerir, y se guarda en vez de corregir `occurred_at`: corregir el
    dato original borra la evidencia de que el reloj estaba mal."""

    detector_version: Mapped[str] = mapped_column(String(16))
    thresholds_version: Mapped[str] = mapped_column(String(16))
    """Los dos, obligatorios. Sin saber qué versión y qué umbrales produjeron un evento,
    comparar dos semanas de datos no significa nada."""

    kind: Mapped[str] = mapped_column(String(40))
    family: Mapped[str] = mapped_column(String(20))
    severity: Mapped[str] = mapped_column(String(10), index=True)

    shift_id: Mapped[UUID | None] = mapped_column(ForeignKey("shifts.id"))
    trip_id: Mapped[UUID | None] = mapped_column(ForeignKey("trips.id"))
    episode_id: Mapped[UUID | None] = mapped_column()
    """Agrupación local del equipo, para decidir si escala el pito sin conexión. No es el
    caso del servidor: aquélla agrupa entre equipos y la atiende una persona."""

    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)

    # ---- columnas generadas: lo que la consola filtra, derivado del payload ----------
    confidence: Mapped[float | None] = mapped_column(
        Float, Computed("(payload ->> 'confidence')::double precision", persisted=True)
    )
    speed_kmh: Mapped[float | None] = mapped_column(
        Float, Computed("(payload ->> 'speed_kmh')::double precision", persisted=True)
    )
    odometer_km: Mapped[float | None] = mapped_column(
        Float, Computed("(payload ->> 'odometer_km')::double precision", persisted=True)
    )
    perclos: Mapped[float | None] = mapped_column(
        Float, Computed("(payload ->> 'perclos')::double precision", persisted=True)
    )
    duration_ms: Mapped[int | None] = mapped_column(
        BigInteger,
        Computed(
            "coalesce((payload ->> 'closure_ms')::bigint, (payload ->> 'duration_ms')::bigint)",
            persisted=True,
        ),
    )
    """Dos nombres distintos en el contrato para la misma pregunta —`closure_ms` en un
    cierre de párpado, `duration_ms` en una mirada fuera de vía— y una sola columna para
    ordenar por duración sin que la consola tenga que saber de los diecisiete tipos."""


class EventoDesconocido(Modelo):
    """Un evento de un tipo que este servidor no conoce, guardado crudo.

    Es la regla de compatibilidad de `swq_contracts.ingest`: un equipo con firmware más
    nuevo que el servidor va a mandar tipos que no existen acá, y descartarlos pierde la
    evidencia de un siniestro por una diferencia de versión. Se guarda el **texto
    original**, sin reserializar: una vuelta por dict y de vuelta a JSON ya reordena
    claves y normaliza números, y entonces deja de ser lo que llegó.

    Tabla aparte y no una fila de `events` porque no se puede: `events` exige una llave
    foránea al tipo y una familia conocida, y la mitad de las columnas del sobre podrían
    venir con otra forma. Mezclarlos convertiría «tolerante a versiones» en «no valida
    nada», que es justo la confusión que el contrato evita.
    """

    __tablename__ = "unknown_events"
    __table_args__ = (
        Index(
            "uq_unknown_events_claimed_event_id",
            "claimed_event_id",
            unique=True,
            postgresql_where=text("claimed_event_id is not null"),
        ),
    )
    """Único parcial y no restricción: es lo que hace idempotente el reintento de un lote
    con eventos de tipo desconocido. El `claimed_event_id` es el UUIDv7 que acuñó el equipo
    —único globalmente—, así que sirve de llave de idempotencia igual que `event_id` en
    `events`. Parcial porque es nulo cuando el evento llegó sin identificador, y en ese caso
    sí se duplica al reintentar: un evento sin identificador ya está mal más allá de ser de
    un tipo nuevo, y duplicarlo es mejor que perderlo."""

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    device_id: Mapped[str] = mapped_column(ForeignKey("devices.device_id"), index=True)
    """El de la credencial. El que el cuerpo afirmaba va en `claimed_device_id`."""
    claimed_device_id: Mapped[str | None] = mapped_column(String(64))
    claimed_event_id: Mapped[str | None] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(80), index=True)
    family: Mapped[str | None] = mapped_column(String(40))
    raw_json: Mapped[str] = mapped_column(Text)
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())


class MuestraDeTelemetria(Modelo):
    """Telemetría cruda, particionada por tiempo y de retención corta.

    **Hoy nada la escribe, y eso es a propósito.** El contrato v1 no tiene un evento de
    telemetría: el kilometraje sale del odómetro acumulado del equipo (`odometer_sample`),
    que es lo que evita reconstruir distancia sumando posiciones en el servidor. La tabla
    se crea ya, y particionada, porque particionar una tabla que ya tiene cien millones de
    filas es una migración con ventana de mantenimiento, y crearla vacía no cuesta nada.

    La llave primaria es `(device_id, sampled_at)` y no un serial: a 1 Hz dos muestras del
    mismo equipo en el mismo segundo son la misma muestra, así que reenviar un lote no
    duplica. Es idempotencia por la forma del dato en vez de por una llave aparte.
    """

    __tablename__ = "telemetry_samples"
    __table_args__ = (
        _en("monitoring_state", MonitoringState, "estado_de_monitoreo_del_contrato"),
        {"postgresql_partition_by": "RANGE (sampled_at)"},
    )

    device_id: Mapped[str] = mapped_column(String(24), primary_key=True)
    """Sin llave foránea a propósito: una llave foránea por fila en la tabla más escrita
    del sistema se paga en cada insert, y la ingesta ya verificó el equipo contra la
    credencial antes de llegar acá."""
    sampled_at: Mapped[datetime] = mapped_column(primary_key=True)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    heading_deg: Mapped[float | None] = mapped_column(Float)
    odometer_km: Mapped[float | None] = mapped_column(Float)
    monitoring_state: Mapped[str | None] = mapped_column(String(24))
    received_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Caso(Modelo):
    """Lo que alguien atiende y cierra. Es la pieza que convierte eventos en producto, y
    la que la tabla `alerts` del sistema anterior no tenía: tenía severidad, pero no
    estado, ni asignado, ni acuse, ni cierre, ni motivo."""

    __tablename__ = "cases"
    __table_args__ = (
        _en("state", EstadoDeCaso, "estado_conocido"),
        _en("severity", Severity, "severidad_del_contrato"),
        _en("resolution_code", CodigoDeResolucion, "codigo_de_resolucion_conocido"),
        CheckConstraint(
            "(state in ('resolved', 'closed', 'auto_closed')) = (resolved_at is not null)",
            name="un_caso_cerrado_tiene_cuando",
        ),
        CheckConstraint(
            "state <> 'assigned' or assigned_to is not null",
            name="un_caso_asignado_tiene_a_quien",
        ),
        Index("ix_cases_abiertos", "sla_due_at", postgresql_where="resolved_at is null"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True)
    opened_at: Mapped[datetime] = mapped_column(index=True)
    state: Mapped[str] = mapped_column(String(16), index=True)
    severity: Mapped[str] = mapped_column(String(10))
    shift_id: Mapped[UUID | None] = mapped_column(ForeignKey("shifts.id"), index=True)
    trip_id: Mapped[UUID | None] = mapped_column(ForeignKey("trips.id"))
    assigned_to: Mapped[str | None] = mapped_column(ForeignKey("operators.operator_id"), index=True)
    """Quién lo tiene. Llave foránea desde el ADR 034: antes era texto libre, y un caso
    asignado a alguien que no existe es un caso que nadie está atendiendo mientras la
    cola dice que sí."""
    acknowledged_at: Mapped[datetime | None] = mapped_column()
    resolved_at: Mapped[datetime | None] = mapped_column()
    sla_due_at: Mapped[datetime | None] = mapped_column()
    resolution_code: Mapped[str | None] = mapped_column(String(24))
    cause: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = columna_creado_en()

    eventos: Mapped[list["VistaDelCaso"]] = relationship(back_populates="caso")


class VistaDelCaso(Modelo):
    """Qué eventos componen un caso.

    Tabla aparte y no una columna `case_id` en `events` por dos razones: `events` es
    append-only, así que no se puede actualizar para agregarle el caso; y la regla de
    agrupación es del worker y configurable, así que tiene que poder reagrupar sin tocar
    la evidencia.
    """

    __tablename__ = "case_events"

    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"), primary_key=True)
    event_id: Mapped[UUID] = mapped_column(ForeignKey("events.event_id"), primary_key=True)
    added_at: Mapped[datetime] = mapped_column(server_default=func.now())

    caso: Mapped[Caso] = relationship(back_populates="eventos")


class ActividadDeCaso(Modelo):
    """La auditoría del caso, append-only. Quién hizo qué y cuándo, sin excepción: si esto
    se puede editar, no es auditoría."""

    __tablename__ = "case_activities"
    __table_args__ = (
        _en("action", AccionDeCaso, "accion_conocida"),
        Index("ix_case_activities_case_at", "case_id", "at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    case_id: Mapped[UUID] = mapped_column(ForeignKey("cases.id"))
    at: Mapped[datetime] = mapped_column(server_default=func.now())
    actor: Mapped[str | None] = mapped_column(ForeignKey("operators.operator_id"))
    """Nulo cuando el actor es el sistema: un vencimiento de SLA no lo hace nadie.

    Llave foránea, y por eso un operador se revoca en vez de borrarse: esta columna es la
    respuesta a «quién atendió esto», y la respuesta no puede apuntar a una fila que ya no
    está."""
    action: Mapped[str] = mapped_column(String(24))
    from_state: Mapped[str | None] = mapped_column(String(16))
    to_state: Mapped[str | None] = mapped_column(String(16))
    note: Mapped[str | None] = mapped_column(Text)


class SaludDeEquipo(Modelo):
    """El último estado conocido de cada equipo: una fila por equipo, no un histórico.

    El histórico ya existe — los latidos son eventos como todo lo demás, y guardarlos dos
    veces los haría divergir. Lo que no se puede responder con la tabla de eventos es la
    pregunta operativa, que es la contraria: **qué equipos llevan callados demasiado
    tiempo.** Eso es un `where last_seen_at < now() - interval` sobre doscientas filas, no
    un `max(occurred_at) group by device_id` sobre cien millones.
    """

    __tablename__ = "device_health"
    __table_args__ = (_en("monitoring_state", MonitoringState, "estado_de_monitoreo_del_contrato"),)

    device_id: Mapped[str] = mapped_column(ForeignKey("devices.device_id"), primary_key=True)
    last_seen_at: Mapped[datetime] = mapped_column(index=True)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column()
    uptime_s: Mapped[int | None] = mapped_column(BigInteger)
    storage_free_mb: Mapped[int | None] = mapped_column(Integer)
    pending_events: Mapped[int | None] = mapped_column(Integer)
    """Cuántos eventos tiene el equipo sin entregar, según él. Es cómo el servidor sabe
    que hay cola pendiente sin esperar a que llegue."""
    monitoring_state: Mapped[str | None] = mapped_column(String(24))
    battery_pct: Mapped[int | None] = mapped_column(SmallInteger)
    last_fault: Mapped[str | None] = mapped_column(String(32))
    last_fault_at: Mapped[datetime | None] = mapped_column()
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now())


class Outbox(Modelo):
    """El outbox del servidor: lo que hay que avisarle al worker, escrito en la misma
    transacción que aceptó el evento.

    Es el mismo principio del outbox del equipo (ADR 020) un nivel más arriba: si el
    worker está caído, un evento aceptado no se pierde. La diferencia es que acá no hay
    tope ni política de descarte — el disco del servidor no es el de un Android en una
    cabina, y un outbox que descarta en el servidor sería perder lo que ya se prometió
    guardar.
    """

    __tablename__ = "outbox"
    __table_args__ = (
        _en("topic", TemaDeOutbox, "tema_conocido"),
        Index("ix_outbox_pendientes", "id", postgresql_where="published_at is null"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    topic: Mapped[str] = mapped_column(String(24))
    event_id: Mapped[UUID | None] = mapped_column(ForeignKey("events.event_id"))
    device_id: Mapped[str | None] = mapped_column(String(24))
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default="{}")
    created_at: Mapped[datetime] = columna_creado_en()
    published_at: Mapped[datetime | None] = mapped_column()
    attempts: Mapped[int] = mapped_column(Integer, server_default="0")
