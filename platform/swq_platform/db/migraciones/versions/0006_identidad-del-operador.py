"""Quien atiende los casos: la tabla de operadores, su contrasena y sus sesiones.

Revision ID: 0006
Revises: 0005

Es el ADR 034 vuelto esquema, y es la pieza que faltaba para que `cases.assigned_to`
signifique algo. Hasta la 0005 esa columna era un `varchar(80)` suelto: un caso se podia
asignar a cualquier cadena de texto, y «quien atendio esto» se contestaba con lo que
alguien hubiera escrito.

Tres tablas, con la misma forma que las del equipo (0003) porque el problema es el mismo:
una credencial de larga vida que no viaja en cada peticion, y un token corto que si. Las
diferencias salen de que del otro lado hay una persona:

- **Dos columnas de bloqueo en la credencial.** El secreto de un equipo son 256 bits
  aleatorios y una contrasena la eligio alguien. Contra una contrasena hay diccionario que
  probar, y scrypt encarece cada intento pero no detiene a quien tiene tiempo.
- **La sesion se puede cerrar.** `device_tokens` no tiene columna de revocacion porque
  revocar un equipo es revocar el equipo entero. Cerrar sesion es otra cosa.

Y dos llaves foraneas sobre tablas que ya existian: `cases.assigned_to` y
`case_activities.actor`. Las dos columnas ya eran `varchar(80)`, asi que la llave entra sin
reescribirlas. Lo que si hace falta es limpiar antes lo que no corresponda a ningun
operador: `update ... set assigned_to = null` sobre los casos cuyo asignado no existe.
Sobre una base de produccion con casos asignados eso perderia a quien los tenia, y por eso
esta migracion lo hace ruidoso en vez de silencioso: deja la constancia en la auditoria del
caso, que es append-only y es el lugar donde esa informacion no se pierde. En `actor` no se
puede hacer lo mismo —esa tabla no acepta `update`, que es justamente lo que la hace
auditoria—, asi que los actores que no corresponden a un operador se dan de alta como
operadores revocados: existieron, hicieron algo, y no pueden volver a entrar.

Lo que esta migracion **no** crea es ningun operador con contrasena. Una clave en el
repositorio es una clave filtrada.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CONSOLA = "swq_console"

PERMISOS: dict[str, dict[str, tuple[str, ...]]] = {
    CONSOLA: {
        "operators": ("select",),
        "operator_credentials": ("select", "update"),
        "operator_sessions": ("select", "insert", "update"),
    }
}
"""La copia congelada, igual que en la 0003. La consola lee quien es y verifica su
contrasena; escribe los intentos fallidos, el bloqueo y la sesion. No puede dar de alta a
nadie: eso es un procedimiento con un administrador, no un endpoint."""

COLUMNAS_ACTUALIZABLES: dict[tuple[str, str], tuple[str, ...]] = {
    (CONSOLA, "operator_credentials"): ("failed_attempts", "locked_until"),
    (CONSOLA, "operator_sessions"): ("revoked_at",),
}
"""Lo unico que la consola cambia de una credencial es el contador de fallos y el bloqueo.
No puede cambiar `secret_hash`: cambiar la contrasena de otro es dar de alta a otro."""

HUERFANOS_ASIGNADOS = """
insert into case_activities (case_id, action, from_state, to_state, note)
select c.id, 'note_added', c.state, c.state,
       'asignado a "' || c.assigned_to || '", que no es un operador de la base (0006)'
  from cases c
 where c.assigned_to is not null
   and not exists (select 1 from operators o where o.operator_id = c.assigned_to)
"""

HUERFANOS_ACTORES = """
insert into operators (operator_id, name, revoked_at, created_at)
select distinct a.actor, a.actor, now(), now()
  from case_activities a
 where a.actor is not null
   and not exists (select 1 from operators o where o.operator_id = a.actor)
"""


def upgrade() -> None:
    op.create_table(
        "operators",
        sa.Column("operator_id", sa.String(length=80), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("email", sa.String(length=200), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.PrimaryKeyConstraint("operator_id", name=op.f("pk_operators")),
        sa.UniqueConstraint("email", name="uq_operators_email"),
    )
    op.create_table(
        "operator_credentials",
        sa.Column("operator_id", sa.String(length=80), nullable=False),
        sa.Column("secret_hash", sa.Text(), nullable=False),
        sa.Column("failed_attempts", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["operators.operator_id"],
            name=op.f("fk_operator_credentials_operator_id"),
        ),
        sa.PrimaryKeyConstraint("operator_id", name=op.f("pk_operator_credentials")),
    )
    op.create_table(
        "operator_sessions",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("operator_id", sa.String(length=80), nullable=False),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["operator_id"],
            ["operators.operator_id"],
            name=op.f("fk_operator_sessions_operator_id"),
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_operator_sessions")),
    )
    op.create_index(op.f("ix_operator_sessions_operator_id"), "operator_sessions", ["operator_id"])
    op.create_index("ix_operator_sessions_expiran", "operator_sessions", ["expires_at"])

    # El orden importa y es este. Primero se dan de alta como revocados los actores de la
    # auditoria, porque un caso asignado a alguien que ademas aparece en la auditoria deja
    # de ser huerfano en cuanto ese operador existe, y conserva a quien lo tenia. Despues la
    # constancia de los que siguen sin corresponder a nadie, que todavia puede leer el
    # nombre viejo. Y al final el `update` que lo borra.
    op.execute(HUERFANOS_ACTORES)
    op.execute(HUERFANOS_ASIGNADOS)
    op.execute(
        "update cases set assigned_to = null where assigned_to is not null "
        "and not exists (select 1 from operators o where o.operator_id = cases.assigned_to)"
    )

    op.create_index(op.f("ix_cases_assigned_to"), "cases", ["assigned_to"])
    op.create_foreign_key(
        op.f("fk_cases_assigned_to"), "cases", "operators", ["assigned_to"], ["operator_id"]
    )
    op.create_foreign_key(
        op.f("fk_case_activities_actor"),
        "case_activities",
        "operators",
        ["actor"],
        ["operator_id"],
    )

    for rol, tablas in PERMISOS.items():
        for tabla, acciones in tablas.items():
            columnas = COLUMNAS_ACTUALIZABLES.get((rol, tabla))
            for accion in acciones:
                if accion == "update" and columnas is not None:
                    op.execute(f"grant update ({', '.join(columnas)}) on {tabla} to {rol}")
                else:
                    op.execute(f"grant {accion} on {tabla} to {rol}")


def downgrade() -> None:
    op.drop_constraint(op.f("fk_case_activities_actor"), "case_activities", type_="foreignkey")
    op.drop_constraint(op.f("fk_cases_assigned_to"), "cases", type_="foreignkey")
    op.drop_index(op.f("ix_cases_assigned_to"), table_name="cases")

    for rol, tablas in PERMISOS.items():
        for tabla in tablas:
            op.execute(f"revoke all on {tabla} from {rol}")
    op.drop_table("operator_sessions")
    op.drop_table("operator_credentials")
    op.drop_table("operators")
