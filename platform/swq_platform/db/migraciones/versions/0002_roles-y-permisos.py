"""Roles de la ingesta y de la consola, con permisos por columna.

Revision ID: 0002
Revises: 0001

Dos roles de grupo, sin login, y los servicios entran con un usuario propio al que se le
concede uno de los dos. Los usuarios y sus claves no estan aqui: una migracion esta en el
repositorio, y una clave en el repositorio es una clave filtrada.

La forma de los permisos sale de una sola pregunta: **que puede hacer cada servicio si lo
comprometen.** De ahi salen las tres cosas que no son obvias:

- **La consola no puede insertar en `events`.** Ni una fila. Un evento es lo que dijo un
  equipo, y si la consola pudiera escribirlo, una deteccion dejaria de ser evidencia de
  algo que paso y pasaria a ser evidencia de que alguien con la consola abierta dijo que
  paso. Esto es el ADR 012 vuelto permiso de Postgres: la procedencia no se sostiene con
  una columna si cualquiera puede llenarla.
- **La ingesta no puede tocar `cases`.** No lee, no escribe. Un caso es trabajo de
  personas; el puente entre un evento y un caso lo cruza el `outbox`, no un `insert`.
- **Dos `update` por columna.** La ingesta puede cerrar un turno (`shifts.ended_at`) pero
  no reasignarlo (`shifts.driver_id`), y puede cerrar un viaje con sus kilometros pero no
  moverlo de turno. La asignacion de conductor viene de la consola; si la ingesta pudiera
  cambiarla, un equipo mal configurado reescribiria a quien pertenece un turno ajeno.

Tres detalles de Postgres que cuestan una tarde cuando no se saben, y que estan aqui
porque el codigo de la ingesta depende de ellos:

- `insert ... on conflict do nothing` necesita **solo** `insert`. `on conflict do update`
  necesita ademas `update` sobre las columnas que toca, y `select` sobre las de la
  condicion; sin eso Postgres responde 42501 y parece un error de la consulta.
- `insert ... returning` necesita `select` sobre las columnas devueltas. Por eso la
  ingesta tiene `select` en `events` aunque no lea eventos: devuelve el `event_id` que
  acaba de aceptar.
- Postgres verifica los permisos sobre **la tabla que nombra la consulta**. Un `insert` o
  un `select` por `telemetry_samples` alcanza con el permiso sobre `telemetry_samples`, y
  el enrutado a la particion no pide nada mas; pero nombrar una particion
  (`telemetry_samples_2027m01`, que es como se lee un mes barato y como una retencion
  suelta uno) si pide el permiso sobre ella. Por eso se concede tambien particion por
  particion, recorriendo el catalogo en vez de escribir los nombres a mano: las del mes que
  viene las va a crear un cron que tendra que repetir este grant.

Los `revoke` del principio no son paranoia: en Postgres 14 y anteriores `public` podia
crear objetos en el esquema `public`, y en cualquier version todo rol nuevo hereda los
permisos concedidos a `public`.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INGESTA = "swq_ingest"
CONSOLA = "swq_console"
ROLES = (INGESTA, CONSOLA)

SECUENCIAS = (
    "unknown_events_id_seq",
    "case_activities_id_seq",
    "outbox_id_seq",
)

# Lo que cada rol puede hacer, tabla por tabla. Escrito como datos y no como una lista de
# `op.execute` para que la prueba de permisos pueda recorrer lo mismo que la migracion
# concedio, en vez de repetir la lista y desincronizarse.
PERMISOS: dict[str, dict[str, tuple[str, ...]]] = {
    INGESTA: {
        "devices": ("select",),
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

# `update` restringido a estas columnas. Lo que no esta aqui y tiene `update` en PERMISOS
# se concede sobre la tabla entera.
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

# `insert` restringido a estas columnas: la ingesta crea el turno que el equipo abrio, pero
# no decide de quien es.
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


def _crear_rol(nombre: str) -> None:
    op.execute(
        f"""
        do $$
        begin
            if not exists (select 1 from pg_roles where rolname = '{nombre}') then
                create role {nombre} nologin;
            end if;
        end
        $$
        """
    )


def _conceder(rol: str, tabla: str, accion: str) -> None:
    columnas = (
        COLUMNAS_ACTUALIZABLES.get((rol, tabla))
        if accion == "update"
        else COLUMNAS_INSERTABLES.get((rol, tabla))
        if accion == "insert"
        else None
    )
    alcance = f" ({', '.join(columnas)})" if columnas else ""
    op.execute(f"grant {accion}{alcance} on {tabla} to {rol}")


def upgrade() -> None:
    op.execute("revoke all on schema public from public")
    op.execute("revoke all on all tables in schema public from public")

    for rol in ROLES:
        _crear_rol(rol)
        op.execute(f"grant usage on schema public to {rol}")

    for rol, tablas in PERMISOS.items():
        for tabla, acciones in tablas.items():
            for accion in acciones:
                _conceder(rol, tabla, accion)

    # Las particiones ya creadas por 0001. Un grant sobre la tabla particionada no baja.
    op.execute(
        f"""
        do $$
        declare particion text;
        begin
            for particion in
                select c.relname
                from pg_class c
                join pg_inherits i on i.inhrelid = c.oid
                join pg_class p on p.oid = i.inhparent
                where p.relname = 'telemetry_samples'
            loop
                execute format('grant insert on %I to {INGESTA}', particion);
                execute format('grant select on %I to {CONSOLA}', particion);
            end loop;
        end
        $$
        """
    )

    for secuencia in SECUENCIAS:
        op.execute(f"grant usage, select on sequence {secuencia} to {INGESTA}")
        op.execute(f"grant usage, select on sequence {secuencia} to {CONSOLA}")


def downgrade() -> None:
    """Quita los permisos, **no los roles.**

    Un rol en Postgres pertenece al cluster y no a la base. Si este `downgrade` hiciera
    `drop role`, revertir una base de pruebas le sacaria la ingesta a la base de al lado,
    y en un cluster compartido el `drop` ni siquiera fallaria: Postgres no ve las
    dependencias que viven en otra base, asi que dejaria permisos colgando de un OID que
    ya no existe. Los permisos si son de esta base, y son lo que esta migracion creo.
    """
    for rol in ROLES:
        op.execute(f"revoke all on all tables in schema public from {rol}")
        op.execute(f"revoke all on all sequences in schema public from {rol}")
        op.execute(f"revoke all on schema public from {rol}")
    op.execute("grant usage on schema public to public")
