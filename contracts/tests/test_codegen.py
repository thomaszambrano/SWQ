"""Los artefactos generados y versionados tienen que coincidir con lo que genera el código.

Esto es lo que impide el modo de falla que el plan quería evitar desde el principio: que
alguien cambie un modelo de Pydantic, no regenere, y que TypeScript y Kotlin sigan
compilando contra un contrato que ya no existe. En el sistema anterior ese desfase era lo
que hacía desaparecer en silencio los eventos de fatiga.

Corre en Python a propósito, no en CI de cada lenguaje: así la guarda funciona sin node y
sin la JVM, y falla en el primer trabajo que corra.
"""

import json
from pathlib import Path

import pytest

from swq_contracts.codegen import RUTA_ESQUEMA, RUTA_KOTLIN, RUTA_TS, generar_kotlin, generar_ts

ARREGLO = "regeneralos con `uv run python -m swq_contracts.codegen`"


@pytest.mark.parametrize(
    ("ruta", "generar"),
    [(RUTA_TS, generar_ts), (RUTA_KOTLIN, generar_kotlin)],
    ids=["typescript", "kotlin"],
)
def test_lo_versionado_coincide_con_el_generador(ruta: Path, generar: object) -> None:
    assert ruta.exists(), f"falta {ruta}: {ARREGLO}"
    assert callable(generar)
    assert ruta.read_text(encoding="utf-8") == generar(), (
        f"{ruta.name} no coincide con lo que genera el código: {ARREGLO}"
    )


def test_el_generador_cubre_todas_las_definiciones_del_esquema() -> None:
    """Ni una definición del esquema se queda sin tipo en los dos lenguajes.

    Sin esto, el generador podría saltarse en silencio una definición que no entienda y
    dejar el tipo sin generar, que es exactamente la forma de falla que estas pruebas
    existen para atrapar.
    """
    definiciones = json.loads(RUTA_ESQUEMA.read_text(encoding="utf-8"))["$defs"]
    ts, kotlin = generar_ts(), generar_kotlin()

    for nombre in definiciones:
        assert nombre in ts, f"{nombre} no aparece en los tipos de TypeScript"
        assert nombre in kotlin, f"{nombre} no aparece en los tipos de Kotlin"
