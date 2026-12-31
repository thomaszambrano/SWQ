"""Que las migraciones y el modelo declarado digan lo mismo, y lo sigan diciendo.

La prueba que importa de este archivo es la de deriva. El modelo de SQLAlchemy es lo que
lee el código y las migraciones son lo que corre en producción, y nada obliga a que sean
iguales: alguien agrega una columna al modelo, las pruebas que usan el modelo pasan, y la
columna no existe en la base del servidor. `compare_metadata` lo detecta antes del
despliegue, que es el único momento en que sirve detectarlo.
"""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, inspect, text

from swq_platform.db import METADATOS
from swq_platform.db.comparacion import OPCIONES
from swq_platform.db.migrar import bajar, configuracion, revision_aplicada, revision_esperada, subir

PREFIJOS = ("pk_", "uq_", "fk_", "ck_", "ix_")
"""Lo que la convención de nombres de `db/base.py` produce. Cualquier otra cosa la nombró
Postgres, y un nombre que puso Postgres cambia cuando cambia el orden de las columnas."""


def test_hay_una_sola_cabeza() -> None:
    """Dos cabezas significan dos ramas de migración sin unir, y `upgrade head` falla en
    el despliegue y no acá."""
    guion = ScriptDirectory.from_config(configuracion())
    assert len(guion.get_heads()) == 1


def test_el_esquema_migrado_coincide_con_el_declarado(motor: Engine) -> None:
    with motor.connect() as conexion:
        contexto = MigrationContext.configure(conexion, opts=OPCIONES)
        diferencias = compare_metadata(contexto, METADATOS)
    assert diferencias == [], f"el modelo y las migraciones difieren: {diferencias}"


def test_la_revision_aplicada_es_la_cabeza(motor: Engine) -> None:
    with motor.connect() as conexion:
        assert revision_aplicada(conexion) == revision_esperada()


def test_todas_las_tablas_declaradas_existen(motor: Engine) -> None:
    presentes = set(inspect(motor).get_table_names())
    assert set(METADATOS.tables) <= presentes


def test_los_nombres_de_las_restricciones_vienen_del_esquema(motor: Engine) -> None:
    """Si Postgres nombró una restricción, el nombre no está en el repositorio, y la
    migración que la borre tendrá que adivinarlo."""
    with motor.connect() as conexion:
        nombres = conexion.execute(
            text(
                "select conname from pg_constraint c "
                "join pg_class t on t.oid = c.conrelid "
                "join pg_namespace n on n.oid = t.relnamespace "
                "where n.nspname = 'public' and t.relname <> 'alembic_version' "
                "and t.relname not like 'telemetry_samples\\_%' "
                # Postgres 17 nombra también los `not null`, y esos nombres no se
                # declaran ni se usan para nada: no hay nada que adivinar.
                "and c.contype <> 'n'"
            )
        ).scalars()
        fuera = [n for n in nombres if not n.startswith(PREFIJOS)]
    assert fuera == []


def test_subir_y_bajar_deja_la_base_como_estaba(vacia: Engine) -> None:
    """Una migración sin `downgrade` que funcione es una migración que no se puede soltar
    cuando el despliegue sale mal, que es cuando hace falta."""
    with vacia.begin() as conexion:
        subir(conexion)
    with vacia.begin() as conexion:
        bajar(conexion)
    sobrantes = sorted(set(inspect(vacia).get_table_names()) - {"alembic_version"})
    assert sobrantes == []
    with vacia.connect() as conexion:
        funciones = conexion.execute(
            text("select proname from pg_proc where proname like 'swq\\_%' order by proname")
        ).scalars()
        assert list(funciones) == [], "una función que sobrevive al `downgrade` lo deja a medias"
        # Los roles sobreviven a propósito —son del clúster, no de la base— pero sus
        # permisos sobre esta base no.
        con_permiso = conexion.execute(
            text(
                "select r.rolname from pg_namespace n "
                "cross join aclexplode(n.nspacl) a "
                "join pg_roles r on r.oid = a.grantee "
                "where n.nspname = 'public' and r.rolname in ('swq_ingest', 'swq_console')"
            )
        ).scalars()
        assert list(con_permiso) == []
