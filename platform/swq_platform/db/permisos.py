"""Qué puede hacer cada servicio contra la base. La política, no su aplicación.

Esto es a los permisos lo que `modelos.py` es a las tablas: la declaración de cómo tiene
que estar la base hoy. Quien la pone así es una migración, y la migración tiene su propia
copia literal de estos valores —congelada, como la siembra de `event_kinds`— porque una
migración que leyera este módulo produciría una base distinta cada vez que cambie la
política, y dejaría de ser historia.

La duplicación es el mecanismo, no un descuido. La prueba de totalidad compara esta
declaración contra los permisos reales de una base recién migrada: si alguien cambia la
política acá y no escribe la migración, la base migrada deja de coincidir y la prueba
falla. Es la misma trampa que `compare_metadata` le pone al modelo.

La forma de todo esto sale de una sola pregunta: **qué puede hacer cada servicio si lo
comprometen.** De ahí salen las tres cosas que no son obvias:

- **La consola no puede insertar en `events`.** Ni una fila. Un evento es lo que dijo un
  equipo, y si la consola pudiera escribirlo, una detección dejaría de ser evidencia de
  algo que pasó y pasaría a ser evidencia de que alguien con la consola abierta dijo que
  pasó. Es el ADR 012 vuelto permiso de Postgres: la procedencia no se sostiene con una
  columna si cualquiera puede llenarla.
- **La ingesta no puede tocar `cases`.** No lee, no escribe. Un caso es trabajo de
  personas; el puente entre un evento y un caso lo cruza el `outbox`.
- **Dos `update` por columna.** La ingesta puede cerrar un turno (`ended_at`) pero no
  reasignarlo (`driver_id`), y la consola al revés. La asignación de conductor viene de la
  consola; si la ingesta pudiera cambiarla, un equipo mal configurado reescribiría a quién
  pertenece un turno ajeno.
"""

INGESTA = "swq_ingest"
CONSOLA = "swq_console"
ROLES = (INGESTA, CONSOLA)

SECUENCIAS = ("unknown_events_id_seq", "case_activities_id_seq", "outbox_id_seq")

PERMISOS: dict[str, dict[str, tuple[str, ...]]] = {
    INGESTA: {
        "devices": ("select",),
        "device_credentials": ("select",),
        "device_tokens": ("select", "insert"),
        "vehicles": ("select",),
        "drivers": ("select",),
        "event_kinds": ("select",),
        "shifts": ("select", "insert", "update"),
        "trips": ("select", "insert", "update"),
        "events": ("select", "insert"),
        "unknown_events": ("select", "insert"),
        "telemetry_samples": ("insert",),
        "device_health": ("select", "insert", "update"),
        "outbox": ("select", "insert", "update"),
    },
    CONSOLA: {
        "devices": ("select", "insert", "update"),
        "vehicles": ("select", "insert", "update"),
        "drivers": ("select", "insert", "update"),
        "event_kinds": ("select",),
        "shifts": ("select", "update"),
        "trips": ("select",),
        "events": ("select",),
        "unknown_events": ("select",),
        "telemetry_samples": ("select",),
        "device_health": ("select",),
        "cases": ("select", "insert", "update"),
        "case_events": ("select", "insert"),
        "case_activities": ("select", "insert"),
        "outbox": ("select",),
    },
}
"""Rol, tabla y acciones. Lo que no está acá no está concedido, y la prueba de permisos
verifica justamente eso: no que lo concedido esté, sino que **nada más** esté."""

COLUMNAS_ACTUALIZABLES: dict[tuple[str, str], tuple[str, ...]] = {
    (INGESTA, "shifts"): ("ended_at", "end_reason"),
    (INGESTA, "trips"): (
        "ended_at",
        "distance_km",
        "monitored_distance_km",
        "duration_s",
        "odometer_end_km",
    ),
    (CONSOLA, "shifts"): ("driver_id", "driver_ref", "identification_method"),
    (CONSOLA, "cases"): (
        "state",
        "severity",
        "assigned_to",
        "acknowledged_at",
        "resolved_at",
        "sla_due_at",
        "resolution_code",
        "cause",
        "notes",
    ),
}
"""`update` restringido a estas columnas. Lo que tiene `update` en `PERMISOS` y no aparece
acá se concede sobre la tabla entera."""

COLUMNAS_INSERTABLES: dict[tuple[str, str], tuple[str, ...]] = {
    (INGESTA, "shifts"): (
        "id",
        "device_id",
        "driver_ref",
        "identification_method",
        "started_at",
        "ended_at",
        "end_reason",
    ),
}
"""La ingesta crea el turno que el equipo abrió, pero no decide de quién es: `driver_id` no
está en la lista."""
