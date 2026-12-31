"""El cierre por vencimiento, y el vocabulario del outbox sin los temas que nadie escribe.

Revision ID: 0005
Revises: 0004

Dos cosas, las dos del ADR 031.

La primera es la que importa: una funcion `security definer` que cierra un caso abandonado.
El worker necesita escribir `state`, `resolved_at` y `resolution_code`, y concederle esas
tres columnas le daria la capacidad de resolver cualquier caso con cualquier codigo, que es
justo lo que el ADR 024 le quita. Postgres no sabe restringir **valores** con un `grant`,
pero si sabe adjuntar el privilegio a una funcion: el cuerpo de esta es la restriccion.

Cuatro detalles del `security definer`, que es una herramienta con filo:

- **`set search_path`**. Sin esto, quien la llame puede poner adelante un esquema suyo con
  una tabla `cases` falsa y la funcion la escribiria con los privilegios del dueno. Es el
  error clasico de esta herramienta.
- **`revoke all from public`**. Una funcion nace ejecutable por `public`; si no se le quita,
  el `grant execute` al worker no restringe nada.
- **Sin SQL dinamico y con parametros tipados.** No hay nada que concatenar y por lo tanto
  nada que inyectar.
- **Las condiciones viven adentro del `where`.** Lo peor que puede hacer quien la llame con
  cualquier uuid es cerrar un caso que ya estaba abandonado, que es la operacion.

La segunda es quitarle dos valores a la restriccion de `outbox.topic`. `device_silent` y
`case_sla_due` estuvieron ahi desde la 0001 sin que nadie los escribiera nunca, porque a los
dos los dispara el paso del tiempo y no una transaccion. Ninguna fila puede existir con esos
temas, asi que estrechar la restriccion no toca datos.
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

WORKER = "swq_worker"

RESTRICCION = "ck_outbox_tema_conocido"
TEMAS_AHORA = ("event_ingested", "sequence_gap")
TEMAS_ANTES = ("case_sla_due", "device_silent", "event_ingested", "sequence_gap")

FIRMA = "swq_cerrar_caso_por_vencimiento(uuid, timestamp with time zone)"

FUNCIONES: dict[str, tuple[str, ...]] = {FIRMA: (WORKER,)}
"""La copia congelada de lo que esta migracion concedio, igual que `PERMISOS` en la 0004.
La prueba de totalidad compara la union de las copias contra `db/permisos.py`."""

CUERPO = """
create or replace function swq_cerrar_caso_por_vencimiento(
    p_caso uuid, p_vencido_antes_de timestamp with time zone
) returns boolean
language plpgsql
security definer
set search_path = pg_catalog, public
as $$
begin
    update cases
       set state = 'auto_closed',
           resolution_code = 'expired',
           resolved_at = now()
     where id = p_caso
       and state = 'open'
       and assigned_to is null
       and acknowledged_at is null
       and resolved_at is null
       and sla_due_at is not null
       and sla_due_at < p_vencido_antes_de;

    if not found then
        return false;
    end if;

    insert into case_activities (case_id, action, from_state, to_state, note)
    values (
        p_caso, 'auto_closed', 'open', 'auto_closed',
        'vencido sin que nadie lo atendiera'
    );
    return true;
end;
$$
"""
"""El actor queda nulo a proposito: no lo cerro nadie, y escribir ahi el nombre del servicio
seria decir que un proceso atendio el caso. Que no haya actor **es** el dato."""


def _restringir(valores: tuple[str, ...]) -> None:
    lista = ", ".join(f"'{valor}'" for valor in sorted(valores))
    op.execute(f"alter table outbox drop constraint {RESTRICCION}")
    op.execute(f"alter table outbox add constraint {RESTRICCION} check (topic in ({lista}))")


def upgrade() -> None:
    _restringir(TEMAS_AHORA)
    op.execute(CUERPO)
    for firma, roles in FUNCIONES.items():
        op.execute(f"revoke all on function {firma} from public")
        for rol in roles:
            op.execute(f"grant execute on function {firma} to {rol}")


def downgrade() -> None:
    for firma in FUNCIONES:
        op.execute(f"drop function if exists {firma}")
    _restringir(TEMAS_ANTES)
