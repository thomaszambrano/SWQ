"""La credencial de larga vida de cada equipo y los tokens cortos que emite.

Revision ID: 0003
Revises: 0002

Es el ADR 005 vuelto esquema: cada equipo tiene su propia credencial, se provisiona una vez
en la instalacion y se revoca sin tocar a los demas. Quien maneja es un atributo del turno,
no la llave de autenticacion.

Dos tablas y no dos columnas en `devices`, por una razon de permisos. La consola tiene
`select` sobre `devices` porque necesita listar la flota, y no hay ninguna pantalla que
necesite el hash del secreto de un equipo. Con las credenciales en `devices` no habria
forma de conceder lo uno sin lo otro: Postgres concede por columna en `update` e `insert`,
pero el `select` por columna obliga a listar columnas en cada consulta y se rompe el dia
que alguien escriba `select *`. Separadas, la concesion es la tabla entera y la consola
simplemente no aparece.

Los permisos de las dos tablas se conceden aqui y no en la 0002 porque en la 0002 todavia
no existen. La 0002 no se vuelve a tocar: es historia, y una migracion que cambia produce
una base distinta segun cuando se corrio.

Lo que esta migracion **no** crea es ninguna credencial. Una clave en el repositorio es una
clave filtrada, y el enrolamiento es un procedimiento con un operador, no un `insert` de
una migracion.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

INGESTA = "swq_ingest"

PERMISOS: dict[str, dict[str, tuple[str, ...]]] = {
    INGESTA: {
        "device_credentials": ("select",),
        "device_tokens": ("select", "insert"),
    }
}
"""La ingesta lee la credencial para verificar un secreto, y escribe tokens al emitirlos.

No tiene `update` sobre `device_tokens` y es deliberado: no hay columna de ultimo uso que
actualizar. Marcar el uso costaria una escritura por peticion de ingesta sobre la misma
fila, y la pregunta que esa columna contestaria —hace cuanto que este equipo esta callado—
ya la contesta `device_health.last_seen_at`, que de todas formas se actualiza.

Tampoco tiene `delete`: barrer los tokens vencidos es trabajo de limpieza, y un token
vencido no sirve aunque la fila siga ahi. La ingesta no necesita poder borrar nada, y
concederselo seria darle a un servicio expuesto el unico privilegio que destruye.
"""


def upgrade() -> None:
    op.create_table(
        "device_credentials",
        sa.Column("device_id", sa.String(length=24), nullable=False),
        sa.Column("secret_hash", sa.Text(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.device_id"], name=op.f("fk_device_credentials_device_id")
        ),
        sa.PrimaryKeyConstraint("device_id", name=op.f("pk_device_credentials")),
    )
    op.create_table(
        "device_tokens",
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("device_id", sa.String(length=24), nullable=False),
        sa.Column(
            "issued_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["device_id"], ["devices.device_id"], name=op.f("fk_device_tokens_device_id")
        ),
        sa.PrimaryKeyConstraint("token_hash", name=op.f("pk_device_tokens")),
    )
    op.create_index(op.f("ix_device_tokens_device_id"), "device_tokens", ["device_id"])
    op.create_index("ix_device_tokens_expiran", "device_tokens", ["expires_at"])

    # Lo que hace idempotente el reintento de un lote con eventos de tipo desconocido. El
    # `claimed_event_id` es el UUIDv7 que acuno el equipo, unico globalmente, y sirve de
    # llave de idempotencia igual que `event_id` en `events`. Parcial porque es nulo cuando
    # el evento llego sin identificador: en ese caso se duplica al reintentar, y duplicarlo
    # es mejor que perderlo.
    op.create_index(
        "uq_unknown_events_claimed_event_id",
        "unknown_events",
        ["claimed_event_id"],
        unique=True,
        postgresql_where=sa.text("claimed_event_id is not null"),
    )

    for rol, tablas in PERMISOS.items():
        for tabla, acciones in tablas.items():
            for accion in acciones:
                op.execute(f"grant {accion} on {tabla} to {rol}")


def downgrade() -> None:
    op.drop_index("uq_unknown_events_claimed_event_id", table_name="unknown_events")

    # El `drop table` se lleva los grants y los indices. Se revocan igual, por si alguien
    # concedio algo mas a mano sobre estas tablas: un grant huerfano sobre un nombre que
    # vuelve a existir despues es como un permiso reaparece sin que nadie lo decida.
    for rol, tablas in PERMISOS.items():
        for tabla in tablas:
            op.execute(f"revoke all on {tabla} from {rol}")
    op.drop_table("device_tokens")
    op.drop_table("device_credentials")
