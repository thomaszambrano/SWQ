"""De dónde sale la cadena de conexión.

Perezoso a propósito, como el `shared/config.py` del backend anterior: importar un módulo
no puede exigir que `SWQ_DATABASE_URL` ya esté en el entorno. Las pruebas conocen el DSN
del Postgres efímero recién cuando el cluster arrancó, y eso pasa después de los imports.

Dos variables y no una, porque son dos privilegios distintos:

- `SWQ_DATABASE_URL` es con la que corre un servicio, y apunta a un rol de login con los
  grants mínimos de ese servicio.
- `SWQ_DATABASE_SUPERUSER_URL` es la que crea bases, roles y extensiones: la usan las
  migraciones y las pruebas, nunca un servicio.

Si fueran una sola, el rol de la ingesta tendría que poder crear roles, y entonces los
grants por columna del paso siguiente no probarían nada.
"""

import os
import re

VARIABLE = "SWQ_DATABASE_URL"
VARIABLE_SUPERUSUARIO = "SWQ_DATABASE_SUPERUSER_URL"

CONDUCTOR = "postgresql+psycopg"
"""psycopg 3. Hay que decirlo: SQLAlchemy, ante un `postgresql://` pelado, importa
psycopg2, que no está instalado, y el error que sale no menciona el conductor. El DSN que
va a `psql`, a `pg_ctl` o a un subproceso de `alembic` es el otro, el pelado, así que la
conversión es una función y no un valor guardado."""

_ESQUEMA = re.compile(r"^postgres(ql)?(\+[a-z0-9_]+)?://")

DSN_DE_PRUEBAS = "SWQ_TEST_DATABASE_URL"
"""La escribe el cluster efímero de `postgres.py` para que las pruebas la encuentren."""


class SinBaseDeDatos(RuntimeError):
    """No hay a dónde conectarse, y decirlo es mejor que fallar en el primer query."""


def dsn() -> str:
    """El DSN del servicio."""
    return _leer(VARIABLE)


def dsn_de_superusuario() -> str:
    """El DSN que puede crear bases y roles. Cae en el del servicio si no está, porque en
    desarrollo local suelen ser el mismo."""
    return os.environ.get(VARIABLE_SUPERUSUARIO) or _leer(VARIABLE)


def para_sqlalchemy(valor: str) -> str:
    """El mismo DSN con el conductor explícito, para `create_engine`."""
    return _ESQUEMA.sub(f"{CONDUCTOR}://", valor, count=1)


def con_base(valor: str, nombre: str) -> str:
    """El mismo DSN apuntando a otra base. Las pruebas crean una por archivo."""
    cabeza, _, _ = valor.rpartition("/")
    return f"{cabeza}/{nombre}"


def _leer(variable: str) -> str:
    valor = os.environ.get(variable)
    if not valor:
        raise SinBaseDeDatos(
            f"falta {variable} en el entorno. Para desarrollo y pruebas, "
            f"`platform/swq_platform/postgres.py` levanta un cluster efímero; "
            f"en CI la provee el servicio de Postgres del workflow"
        )
    return valor
