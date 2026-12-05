"""Correr las migraciones desde Python, y no sólo desde la línea de comandos.

Existe porque las pruebas necesitan migrar una base recién creada antes de cada archivo, y
porque el arranque del servidor va a tener que verificar que la base está en la revisión
que el código espera. Las dos cosas serían un `subprocess` a `alembic` si este módulo no
estuviera; y un `subprocess` dentro de una prueba hereda un entorno que no controla y falla
por razones que no tienen que ver con lo que se está probando.
"""

from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import Connection

RAIZ = Path(__file__).resolve().parents[2]
"""La carpeta `platform/`, donde vive `alembic.ini`."""

INI = RAIZ / "alembic.ini"


def configuracion(conexion: Connection | None = None, url: str | None = None) -> Config:
    """La configuración de Alembic.

    Si se le pasa una conexión, `env.py` la reusa en vez de abrir otra: así la migración
    corre adentro de la transacción de quien llama, que es lo que permite a una prueba
    migrar y revertir sin dejar nada afuera.
    """
    cfg = Config(str(INI))
    cfg.set_main_option("script_location", str(RAIZ / "swq_platform" / "db" / "migraciones"))
    if url is not None:
        cfg.set_main_option("sqlalchemy.url", url)
        cfg.cmd_opts = _opciones_x(f"url={url}")
    if conexion is not None:
        cfg.attributes["connection"] = conexion
    return cfg


def _opciones_x(*valores: str) -> Any:
    """`-x clave=valor` armado a mano, que es lo que `env.py` lee con `get_x_argument`."""

    class Opciones:
        x: list[str] = list(valores)  # noqa: RUF012

    return Opciones()


def subir(conexion: Connection, revision: str = "head") -> None:
    command.upgrade(configuracion(conexion), revision)


def bajar(conexion: Connection, revision: str = "base") -> None:
    command.downgrade(configuracion(conexion), revision)


def revision_aplicada(conexion: Connection) -> str | None:
    return MigrationContext.configure(conexion).get_current_revision()


def revision_esperada() -> str:
    """La cabeza del árbol de migraciones. Si hay dos, es un error y se quiere la excepción."""
    return ScriptDirectory.from_config(configuracion()).get_current_head() or ""
