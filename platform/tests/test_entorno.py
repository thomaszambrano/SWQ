"""Que en CI el Postgres sea el que el workflow declaró, y no uno de repuesto.

`conftest.py` tiene un plan B: si el entorno no trae un DSN, levanta un clúster con
`initdb`. Es lo correcto para la máquina de quien desarrolla, y es un peligro en CI, porque
convierte "el servicio de Postgres no arrancó" en un log verde. Esta prueba no se saltea
cuando no está en CI: se vuelve trivialmente verdadera, que no es lo mismo.
"""

import os

from swq_platform.postgres import dsn_del_entorno

EN_CI = "GITHUB_ACTIONS"


def test_en_ci_la_base_viene_del_servicio_del_workflow() -> None:
    enci = os.environ.get(EN_CI) == "true"
    assert not enci or dsn_del_entorno() is not None, (
        "el workflow declara un servicio de Postgres y su DSN no llegó al entorno: "
        "las pruebas del esquema estarían corriendo contra un clúster de repuesto"
    )
