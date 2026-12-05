"""Esquema inicial: equipos, turnos, viajes, eventos, casos y telemetria.

Revision ID: 0001
Revises:

Lo que esta migracion agrega mas alla de las tablas, y por que:

- **Las particiones de `telemetry_samples`.** Una por mes del trimestre en curso y una por
  omision. La de omision no es decoracion: sin ella, un insert con una fecha fuera de todo
  rango falla, y la ingesta perderia telemetria por no haberle creado la particion del mes
  que viene. Con ella la fila entra y un cron la reubica.
- **Dos triggers de append-only**, sobre `events` y sobre `case_activities`. Los grants del
  paso siguiente ya impiden que un servicio actualice evidencia, pero un grant protege de
  lo que el servicio hace y no de lo que alguien hace con psql un martes. El trigger si.
- **La siembra de `event_kinds`**, con los diecisiete tipos del contrato v1 escritos
  literalmente.

Esa ultima decision merece una linea, porque la tentacion es importar `swq_contracts` y
recorrer `PAYLOADS`. No se hace: una migracion tiene que producir siempre la misma base,
y una que lee el contrato de hoy produce una base distinta cuando el contrato cambie, con
lo cual deja de ser historia y pasa a ser una funcion del presente. Los valores van
literales y congelados; que esta lista y el contrato digan lo mismo lo vigila una prueba
de totalidad, y el dia que el contrato gane un tipo esa prueba exige la migracion que
falta en vez de inventarla sola.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TIPOS_DEL_CONTRATO_V1 = (
    # (kind, family, is_detection) — taxonomia v1, ADR 013. No hay `microsleep`: un
    # microsueno es un cierre que paso un umbral, no un tipo de evento.
    ("prolonged_eye_closure", "drowsiness", True),
    ("perclos_high", "drowsiness", True),
    ("drowsiness_detected", "drowsiness", True),
    ("gaze_off_road", "distraction", True),
    ("monitoring_state_changed", "observability", False),
    ("alert_raised", "interaction", False),
    ("alert_escalated", "interaction", False),
    ("alert_acknowledged", "interaction", False),
    ("alert_timeout", "interaction", False),
    ("alert_delivery_failed", "interaction", False),
    ("shift_start", "operation", False),
    ("shift_end", "operation", False),
    ("trip_start", "operation", False),
    ("trip_end", "operation", False),
    ("odometer_sample", "operation", False),
    ("heartbeat", "health", False),
    ("device_fault", "health", False),
)

PARTICIONES = (
    ("telemetry_samples_2026m12", "2026-12-01", "2027-01-01"),
    ("telemetry_samples_2027m01", "2027-01-01", "2027-02-01"),
    ("telemetry_samples_2027m02", "2027-02-01", "2027-03-01"),
)

APPEND_ONLY = ("events", "case_activities")


def upgrade() -> None:
    op.create_table(
        "drivers",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("external_ref", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_drivers")),
        sa.UniqueConstraint("external_ref", name=op.f("uq_drivers_external_ref")),
    )
    op.create_table(
        "event_kinds",
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("family", sa.String(length=20), nullable=False),
        sa.Column("is_detection", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "family in ('distraction', 'drowsiness', 'health', 'interaction',"
            " 'observability', 'operation')",
            name=op.f("ck_event_kinds_familia_del_contrato"),
        ),
        sa.PrimaryKeyConstraint("kind", name=op.f("pk_event_kinds")),
        sa.UniqueConstraint("kind", "family", name=op.f("uq_event_kinds_kind_family")),
    )
    op.create_table(
        "telemetry_samples",
        sa.Column("device_id", sa.String(length=24), nullable=False),
        sa.Column("sampled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("lat", sa.Float(), nullable=True),
        sa.Column("lng", sa.Float(), nullable=True),
        sa.Column("speed_kmh", sa.Float(), nullable=True),
        sa.Column("heading_deg", sa.Float(), nullable=True),
        sa.Column("odometer_km", sa.Float(), nullable=True),
        sa.Column("monitoring_state", sa.String(length=24), nullable=True),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "monitoring_state in ('active', 'camera_blocked', 'camera_disconnected',"
            " 'face_partial', 'low_confidence', 'low_light', 'no_face')",
            name=op.f("ck_telemetry_samples_estado_de_monitoreo_del_contrato"),
        ),
        sa.PrimaryKeyConstraint("device_id", "sampled_at", name=op.f("pk_telemetry_samples")),
        postgresql_partition_by="RANGE (sampled_at)",
    )
    op.create_table(
        "vehicles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("plate", sa.String(length=16), nullable=False),
        sa.Column("label", sa.String(length=80), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vehicles")),
        sa.UniqueConstraint("plate", name=op.f("uq_vehicles_plate")),
    )
    op.create_table(
        "devices",
        sa.Column("device_id", sa.String(length=24), nullable=False),
        sa.Column("vehicle_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(length=80), nullable=True),
        sa.Column("enrolled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "device_id ~ '^dev_[0-9a-f]{16}$'", name=op.f("ck_devices_forma_del_contrato")
        ),
        sa.ForeignKeyConstraint(
            ["vehicle_id"], ["vehicles.id"], name=op.f("fk_devices_vehicle_id")
        ),
        sa.PrimaryKeyConstraint("device_id", name=op.f("pk_devices")),
    )
    op.create_table(
        "device_health",
        sa.Column("device_id", sa.String(length=24), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("uptime_s", sa.BigInteger(), nullable=True),
        sa.Column("storage_free_mb", sa.Integer(), nullable=True),
        sa.Column("pending_events", sa.Integer(), nullable=True),
        sa.Column("monitoring_state", sa.String(length=24), nullable=True),
        sa.Column("battery_pct", sa.SmallInteger(), nullable=True),
        sa.Column("last_fault", sa.String(length=32), nullable=True),
        sa.Column("last_fault_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "monitoring_state in ('active', 'camera_blocked', 'camera_disconnected',"
            " 'face_partial', 'low_confidence', 'low_light', 'no_face')",
            name=op.f("ck_device_health_estado_de_monitoreo_del_contrato"),
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.device_id"], name=op.f("fk_device_health_device_id")
        ),
        sa.PrimaryKeyConstraint("device_id", name=op.f("pk_device_health")),
    )
    op.create_index(
        op.f("ix_device_health_last_seen_at"), "device_health", ["last_seen_at"], unique=False
    )
    op.create_table(
        "shifts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.String(length=24), nullable=False),
        sa.Column("driver_id", sa.Uuid(), nullable=True),
        sa.Column("driver_ref", sa.String(length=64), nullable=True),
        sa.Column("identification_method", sa.String(length=24), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_reason", sa.String(length=32), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.device_id"], name=op.f("fk_shifts_device_id")
        ),
        sa.ForeignKeyConstraint(["driver_id"], ["drivers.id"], name=op.f("fk_shifts_driver_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_shifts")),
    )
    op.create_index(op.f("ix_shifts_device_id"), "shifts", ["device_id"], unique=False)
    op.create_index(op.f("ix_shifts_driver_id"), "shifts", ["driver_id"], unique=False)
    op.create_index(op.f("ix_shifts_started_at"), "shifts", ["started_at"], unique=False)
    op.create_table(
        "unknown_events",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("device_id", sa.String(length=24), nullable=False),
        sa.Column("claimed_device_id", sa.String(length=64), nullable=True),
        sa.Column("claimed_event_id", sa.String(length=64), nullable=True),
        sa.Column("kind", sa.String(length=80), nullable=False),
        sa.Column("family", sa.String(length=40), nullable=True),
        sa.Column("raw_json", sa.Text(), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.device_id"], name=op.f("fk_unknown_events_device_id")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_unknown_events")),
    )
    op.create_index(
        op.f("ix_unknown_events_device_id"), "unknown_events", ["device_id"], unique=False
    )
    op.create_index(op.f("ix_unknown_events_kind"), "unknown_events", ["kind"], unique=False)
    op.create_table(
        "trips",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("shift_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("distance_km", sa.Float(), nullable=True),
        sa.Column("monitored_distance_km", sa.Float(), nullable=True),
        sa.Column("duration_s", sa.Integer(), nullable=True),
        sa.Column("odometer_start_km", sa.Float(), nullable=True),
        sa.Column("odometer_end_km", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "monitored_distance_km is null or distance_km is null"
            " or monitored_distance_km <= distance_km",
            name=op.f("ck_trips_lo_monitoreado_cabe_en_lo_recorrido"),
        ),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"], name=op.f("fk_trips_shift_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_trips")),
    )
    op.create_index(op.f("ix_trips_shift_id"), "trips", ["shift_id"], unique=False)
    op.create_index(op.f("ix_trips_started_at"), "trips", ["started_at"], unique=False)
    op.create_table(
        "cases",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("shift_id", sa.Uuid(), nullable=True),
        sa.Column("trip_id", sa.Uuid(), nullable=True),
        sa.Column("assigned_to", sa.String(length=80), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sla_due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolution_code", sa.String(length=24), nullable=True),
        sa.Column("cause", sa.String(length=200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "(state in ('resolved', 'closed', 'auto_closed')) = (resolved_at is not null)",
            name=op.f("ck_cases_un_caso_cerrado_tiene_cuando"),
        ),
        sa.CheckConstraint(
            "resolution_code in ('confirmed_true', 'device_fault', 'driver_unreachable',"
            " 'duplicate', 'expired', 'false_alarm')",
            name=op.f("ck_cases_codigo_de_resolucion_conocido"),
        ),
        sa.CheckConstraint(
            "severity in ('critical', 'info', 'warning')",
            name=op.f("ck_cases_severidad_del_contrato"),
        ),
        sa.CheckConstraint(
            "state <> 'assigned' or assigned_to is not null",
            name=op.f("ck_cases_un_caso_asignado_tiene_a_quien"),
        ),
        sa.CheckConstraint(
            "state in ('acknowledged', 'assigned', 'auto_closed', 'closed', 'open', 'resolved')",
            name=op.f("ck_cases_estado_conocido"),
        ),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"], name=op.f("fk_cases_shift_id")),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], name=op.f("fk_cases_trip_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_cases")),
    )
    op.create_index(
        "ix_cases_abiertos",
        "cases",
        ["sla_due_at"],
        unique=False,
        postgresql_where="resolved_at is null",
    )
    op.create_index(op.f("ix_cases_opened_at"), "cases", ["opened_at"], unique=False)
    op.create_index(op.f("ix_cases_shift_id"), "cases", ["shift_id"], unique=False)
    op.create_index(op.f("ix_cases_state"), "cases", ["state"], unique=False)
    op.create_table(
        "events",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("device_id", sa.String(length=24), nullable=False),
        sa.Column("seq", sa.BigInteger(), nullable=False),
        sa.Column("schema_version", sa.String(length=8), nullable=False),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("uptime_ms", sa.BigInteger(), nullable=False),
        sa.Column(
            "received_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("clock_skew_ms", sa.BigInteger(), nullable=True),
        sa.Column("detector_version", sa.String(length=16), nullable=False),
        sa.Column("thresholds_version", sa.String(length=16), nullable=False),
        sa.Column("kind", sa.String(length=40), nullable=False),
        sa.Column("family", sa.String(length=20), nullable=False),
        sa.Column("severity", sa.String(length=10), nullable=False),
        sa.Column("shift_id", sa.Uuid(), nullable=True),
        sa.Column("trip_id", sa.Uuid(), nullable=True),
        sa.Column("episode_id", sa.Uuid(), nullable=True),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "confidence",
            sa.Float(),
            sa.Computed("(payload ->> 'confidence')::double precision", persisted=True),
            nullable=True,
        ),
        sa.Column(
            "speed_kmh",
            sa.Float(),
            sa.Computed("(payload ->> 'speed_kmh')::double precision", persisted=True),
            nullable=True,
        ),
        sa.Column(
            "odometer_km",
            sa.Float(),
            sa.Computed("(payload ->> 'odometer_km')::double precision", persisted=True),
            nullable=True,
        ),
        sa.Column(
            "perclos",
            sa.Float(),
            sa.Computed("(payload ->> 'perclos')::double precision", persisted=True),
            nullable=True,
        ),
        sa.Column(
            "duration_ms",
            sa.BigInteger(),
            sa.Computed(
                "coalesce((payload ->> 'closure_ms')::bigint, (payload ->> 'duration_ms')::bigint)",
                persisted=True,
            ),
            nullable=True,
        ),
        sa.CheckConstraint(
            "jsonb_typeof(payload) = 'object'", name=op.f("ck_events_el_payload_es_un_objeto")
        ),
        sa.CheckConstraint(
            "payload ->> 'kind' = kind", name=op.f("ck_events_el_payload_declara_su_tipo")
        ),
        sa.CheckConstraint(
            "severity in ('critical', 'info', 'warning')",
            name=op.f("ck_events_severidad_del_contrato"),
        ),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.device_id"], name=op.f("fk_events_device_id")
        ),
        sa.ForeignKeyConstraint(
            ["kind", "family"],
            ["event_kinds.kind", "event_kinds.family"],
            name="fk_events_kind_family",
        ),
        sa.ForeignKeyConstraint(["shift_id"], ["shifts.id"], name=op.f("fk_events_shift_id")),
        sa.ForeignKeyConstraint(["trip_id"], ["trips.id"], name=op.f("fk_events_trip_id")),
        sa.PrimaryKeyConstraint("event_id", name=op.f("pk_events")),
        sa.UniqueConstraint("device_id", "seq", name=op.f("uq_events_device_id_seq")),
    )
    op.create_index(
        "ix_events_device_occurred", "events", ["device_id", "occurred_at"], unique=False
    )
    op.create_index(op.f("ix_events_severity"), "events", ["severity"], unique=False)
    op.create_index("ix_events_shift_occurred", "events", ["shift_id", "occurred_at"], unique=False)
    op.create_table(
        "case_activities",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column(
            "at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.Column("actor", sa.String(length=80), nullable=True),
        sa.Column("action", sa.String(length=24), nullable=False),
        sa.Column("from_state", sa.String(length=16), nullable=True),
        sa.Column("to_state", sa.String(length=16), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.CheckConstraint(
            "action in ('acknowledged', 'assigned', 'auto_closed', 'closed', 'event_added',"
            " 'note_added', 'opened', 'resolved', 'severity_changed')",
            name=op.f("ck_case_activities_accion_conocida"),
        ),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_case_activities_case_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_case_activities")),
    )
    op.create_index(
        "ix_case_activities_case_at", "case_activities", ["case_id", "at"], unique=False
    )
    op.create_table(
        "case_events",
        sa.Column("case_id", sa.Uuid(), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column(
            "added_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False
        ),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], name=op.f("fk_case_events_case_id")),
        sa.ForeignKeyConstraint(
            ["event_id"], ["events.event_id"], name=op.f("fk_case_events_event_id")
        ),
        sa.PrimaryKeyConstraint("case_id", "event_id", name=op.f("pk_case_events")),
    )
    op.create_table(
        "outbox",
        sa.Column("id", sa.BigInteger(), autoincrement=True, nullable=False),
        sa.Column("topic", sa.String(length=24), nullable=False),
        sa.Column("event_id", sa.Uuid(), nullable=True),
        sa.Column("device_id", sa.String(length=24), nullable=True),
        sa.Column(
            "payload", postgresql.JSONB(astext_type=sa.Text()), server_default="{}", nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("attempts", sa.Integer(), server_default="0", nullable=False),
        sa.CheckConstraint(
            "topic in ('case_sla_due', 'device_silent', 'event_ingested', 'sequence_gap')",
            name=op.f("ck_outbox_tema_conocido"),
        ),
        sa.ForeignKeyConstraint(["event_id"], ["events.event_id"], name=op.f("fk_outbox_event_id")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_outbox")),
    )
    op.create_index(
        "ix_outbox_pendientes",
        "outbox",
        ["id"],
        unique=False,
        postgresql_where="published_at is null",
    )

    # ------------------------------------------------------------------ particiones
    for nombre, desde, hasta in PARTICIONES:
        op.execute(
            f"create table {nombre} partition of telemetry_samples "
            f"for values from ('{desde}') to ('{hasta}')"
        )
    op.execute("create table telemetry_samples_default partition of telemetry_samples default")

    # -------------------------------------------------------------- append-only real
    op.execute(
        """
        create or replace function swq_solo_insertar() returns trigger
        language plpgsql as $$
        begin
            raise exception
                'la tabla % es append-only: % no esta permitido', tg_table_name, tg_op
                using errcode = 'restrict_violation';
        end;
        $$
        """
    )
    for tabla in APPEND_ONLY:
        op.execute(
            f"create trigger {tabla}_append_only before update or delete on {tabla} "
            f"for each statement execute function swq_solo_insertar()"
        )

    # ------------------------------------------------------- los tipos del contrato
    op.bulk_insert(
        sa.table(
            "event_kinds",
            sa.column("kind", sa.String),
            sa.column("family", sa.String),
            sa.column("is_detection", sa.Boolean),
        ),
        [
            {"kind": kind, "family": family, "is_detection": deteccion}
            for kind, family, deteccion in TIPOS_DEL_CONTRATO_V1
        ],
    )


def downgrade() -> None:
    for tabla in APPEND_ONLY:
        op.execute(f"drop trigger if exists {tabla}_append_only on {tabla}")
    op.execute("drop function if exists swq_solo_insertar()")
    op.drop_index(
        "ix_outbox_pendientes", table_name="outbox", postgresql_where="published_at is null"
    )
    op.drop_table("outbox")
    op.drop_table("case_events")
    op.drop_index("ix_case_activities_case_at", table_name="case_activities")
    op.drop_table("case_activities")
    op.drop_index("ix_events_shift_occurred", table_name="events")
    op.drop_index(op.f("ix_events_severity"), table_name="events")
    op.drop_index("ix_events_device_occurred", table_name="events")
    op.drop_table("events")
    op.drop_index(op.f("ix_cases_state"), table_name="cases")
    op.drop_index(op.f("ix_cases_shift_id"), table_name="cases")
    op.drop_index(op.f("ix_cases_opened_at"), table_name="cases")
    op.drop_index("ix_cases_abiertos", table_name="cases", postgresql_where="resolved_at is null")
    op.drop_table("cases")
    op.drop_index(op.f("ix_trips_started_at"), table_name="trips")
    op.drop_index(op.f("ix_trips_shift_id"), table_name="trips")
    op.drop_table("trips")
    op.drop_index(op.f("ix_unknown_events_kind"), table_name="unknown_events")
    op.drop_index(op.f("ix_unknown_events_device_id"), table_name="unknown_events")
    op.drop_table("unknown_events")
    op.drop_index(op.f("ix_shifts_started_at"), table_name="shifts")
    op.drop_index(op.f("ix_shifts_driver_id"), table_name="shifts")
    op.drop_index(op.f("ix_shifts_device_id"), table_name="shifts")
    op.drop_table("shifts")
    op.drop_index(op.f("ix_device_health_last_seen_at"), table_name="device_health")
    op.drop_table("device_health")
    op.drop_table("devices")
    op.drop_table("vehicles")
    op.drop_table("telemetry_samples")
    op.drop_table("event_kinds")
    op.drop_table("drivers")
