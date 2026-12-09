"""El rol del worker y sus permisos.

Revision ID: 0004
Revises: 0003

El worker es el tercer servicio (ADR 029) y el primero que escribe casos. Esta migracion no
crea ninguna tabla: todas existen desde la 0001. Lo unico que hace es crear el rol
`swq_worker` y concederle lo que necesita, que es un conjunto que no se parece al de los
otros dos.

Lo que lo distingue, y que es la razon de que sea un rol aparte en vez de reusar el de la
consola:

- **`select` sobre `events` y nada mas sobre `events`.** El worker lee evidencia y decide
  que hay que atender. No la puede escribir ni corregir, igual que la consola (ADR 024).
- **`insert` y `update` sobre `cases`, pero por columna.** Puede abrir un caso y escalarle
  la severidad con su plazo; no puede asignarlo, acusarlo ni resolverlo. Eso es trabajo de
  personas y vive en el rol de la consola.
- **`update (driver_id) on shifts`.** Es el unico que lo tiene. La ingesta crea el turno con
  el `driver_ref` que mando el equipo y no puede resolverlo a un conductor de la flota
  (ADR 024); el worker si, porque resolver una referencia a una llave foranea es mecanico y
  no una decision de nadie.
- **`update` sobre `outbox` restringido a `published_at`, `attempts` y `payload`.** Las dos
  primeras son el lazo del ADR 029: marcar lo procesado y contar los intentos. La tercera es
  el veredicto de un aviso de hueco, que se escribe en la fila que lo pidio.

Lo que **no** tiene, y conviene que se vea en la lista: ni `delete` en ninguna tabla, ni
`insert` en `outbox` —no escribe avisos, los lee—, ni acceso a `device_credentials`,
`device_tokens` o `telemetry_samples`. Un worker comprometido puede abrir casos falsos, que
es ruido en una cola de trabajo, y no puede fabricar un evento ni hablar como un equipo.

La 0002 no se vuelve a tocar: es historia. Esta migracion congela su propia copia de lo que
concedio, igual que la 0003, y la prueba de totalidad compara la union de las copias contra
`db/permisos.py`.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORKER = "swq_worker"

PERMISOS: dict[str, dict[str, tuple[str, ...]]] = {
    WORKER: {
        "devices": ("select",),
        "drivers": ("select",),
        "event_kinds": ("select",),
        "shifts": ("select", "update"),
        "trips": ("select",),
        "events": ("select",),
        "cases": ("select", "insert", "update"),
        "case_events": ("select", "insert"),
        "case_activities": ("select", "insert"),
        "outbox": ("select", "update"),
    }
}

COLUMNAS_ACTUALIZABLES: dict[tuple[str, str], tuple[str, ...]] = {
    (WORKER, "shifts"): ("driver_id",),
    (WORKER, "cases"): ("severity", "sla_due_at"),
    (WORKER, "outbox"): ("published_at", "attempts", "payload"),
}

COLUMNAS_INSERTABLES: dict[tuple[str, str], tuple[str, ...]] = {
    (WORKER, "cases"): (
        "id",
        "opened_at",
        "state",
        "severity",
        "shift_id",
        "trip_id",
        "sla_due_at",
    ),
}

SECUENCIAS = ("case_activities_id_seq",)
"""La auditoria del caso es la unica tabla con secuencia en la que el worker inserta.

`insert into case_activities` sin esto falla con `permission denied for sequence`, que es un
error que no menciona la tabla y manda a buscar donde no es.
"""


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
    for rol in PERMISOS:
        _crear_rol(rol)
        op.execute(f"grant usage on schema public to {rol}")

    for rol, tablas in PERMISOS.items():
        for tabla, acciones in tablas.items():
            for accion in acciones:
                _conceder(rol, tabla, accion)

    for secuencia in SECUENCIAS:
        op.execute(f"grant usage, select on sequence {secuencia} to {WORKER}")


def downgrade() -> None:
    """Quita los permisos, **no el rol**, por la razon que explica el `downgrade` de la
    0002: un rol pertenece al cluster y no a la base, y borrarlo desde aqui le sacaria el
    worker a la base de al lado."""
    for rol in PERMISOS:
        op.execute(f"revoke all on all tables in schema public from {rol}")
        op.execute(f"revoke all on all sequences in schema public from {rol}")
        op.execute(f"revoke all on schema public from {rol}")
