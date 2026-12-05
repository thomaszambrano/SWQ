"""Un Postgres de verdad, efímero, para pruebas y desarrollo.

Las pruebas del esquema no sirven contra SQLite ni contra un doble. Lo que se está
probando es justamente lo que sólo Postgres hace: columnas generadas, llaves foráneas
compuestas, particiones por rango, triggers que impiden el `update`, y grants por columna.
Un doble que acepte todo eso sin quejarse probaría que el doble no se queja.

Dos caminos, y el orden importa:

1. si el entorno ya trae `SWQ_DATABASE_SUPERUSER_URL` o `SWQ_DATABASE_URL` —que es el caso
   de CI, donde el servicio de Postgres del workflow la pone—, se usa ésa;
2. si no, se levanta un cluster propio con `initdb` y `pg_ctl` en un directorio temporal.

Y si no hay ninguno de los dos, **se levanta una excepción en vez de saltarse las
pruebas.** Un `skip` en un log verde es indistinguible de un pase, que es el mismo
argumento por el que la guarda de gitleaks se prueba antes de usarse.
"""

import os
import shutil
import socket
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from glob import glob
from pathlib import Path

from .db.dsn import VARIABLE, VARIABLE_SUPERUSUARIO

USUARIO = "swq_test_super"
BASE = "swq_test"

DONDE_BUSCAR = (
    "/Library/PostgreSQL/*/bin",  # el instalador de EDB en macOS
    "/opt/homebrew/opt/postgresql@*/bin",  # homebrew, Apple Silicon
    "/usr/local/opt/postgresql@*/bin",  # homebrew, Intel
    "/usr/lib/postgresql/*/bin",  # Debian y Ubuntu
)
"""`initdb` y `pg_ctl` no quedan en el PATH en ninguna de las instalaciones habituales, así
que hay que ir a buscarlos. La lista es explícita y no un `find /`: una búsqueda a ciegas
encontraría el Postgres de un contenedor o de otro proyecto."""


class SinPostgres(RuntimeError):
    """No hay Postgres ni forma de levantar uno. Las pruebas del esquema fallan, no se
    saltan: lo que no se puede verificar no se puede declarar verde."""


@dataclass(frozen=True, slots=True)
class Cluster:
    """Un Postgres corriendo, con su DSN de superusuario."""

    dsn: str
    puerto: int
    directorio: Path


def binario(nombre: str) -> str | None:
    """Donde está `initdb` o `pg_ctl`, o `None`."""
    if ruta := shutil.which(nombre):
        return ruta
    for patron in DONDE_BUSCAR:
        for carpeta in sorted(glob(patron), reverse=True):  # la versión más nueva primero
            candidato = Path(carpeta) / nombre
            if candidato.is_file() and os.access(candidato, os.X_OK):
                return str(candidato)
    return None


def dsn_del_entorno() -> str | None:
    """El DSN que ya existe, si CI o el desarrollador puso uno."""
    return os.environ.get(VARIABLE_SUPERUSUARIO) or os.environ.get(VARIABLE)


def puerto_libre() -> int:
    """Un puerto que el sistema operativo acaba de decir que está libre.

    Queda una carrera teórica entre cerrar el socket y que `pg_ctl` lo tome. Se asume:
    la alternativa es un puerto fijo, que choca de verdad y no en teoría cuando hay dos
    corridas de pruebas a la vez.
    """
    with closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@contextmanager
def cluster_efimero() -> Iterator[Cluster]:
    """Levanta un Postgres en un directorio temporal y lo apaga al salir."""
    initdb, pg_ctl = binario("initdb"), binario("pg_ctl")
    if not initdb or not pg_ctl:
        raise SinPostgres(
            "no se encontró `initdb` ni `pg_ctl`, y el entorno no trae "
            f"{VARIABLE_SUPERUSUARIO} ni {VARIABLE}. Instalá Postgres, o exportá "
            "el DSN de uno que ya corra"
        )

    with tempfile.TemporaryDirectory(prefix="swq-pg-") as carpeta:
        datos = Path(carpeta) / "datos"
        puerto = puerto_libre()
        # --auth=trust y fsync off: es un cluster de usar y tirar en localhost. Durar y
        # ser seguro no son requisitos acá; arrancar rápido sí.
        _correr([initdb, "-D", str(datos), "-U", USUARIO, "--auth=trust", "--no-sync"])
        (datos / "postgresql.auto.conf").write_text(
            f"port = {puerto}\n"
            "listen_addresses = '127.0.0.1'\n"
            "fsync = off\n"
            "full_page_writes = off\n"
            "synchronous_commit = off\n",
            encoding="utf-8",
        )
        registro = Path(carpeta) / "postgres.log"
        _correr([pg_ctl, "-D", str(datos), "-l", str(registro), "-w", "start"], registro)
        try:
            dsn = f"postgresql://{USUARIO}@127.0.0.1:{puerto}/postgres"
            yield Cluster(dsn=dsn, puerto=puerto, directorio=datos)
        finally:
            _correr([pg_ctl, "-D", str(datos), "-m", "immediate", "-w", "stop"], registro)


def _correr(orden: list[str], registro: Path | None = None) -> None:
    hecho = subprocess.run(orden, capture_output=True, text=True, check=False)
    if hecho.returncode == 0:
        return
    detalle = (hecho.stderr or hecho.stdout).strip()
    if registro and registro.exists():
        detalle = f"{detalle}\n--- postgres.log ---\n{registro.read_text(encoding='utf-8')}"
    raise SinPostgres(f"`{Path(orden[0]).name}` falló:\n{detalle}")
