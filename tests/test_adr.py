"""Guarda del registro de decisiones.

No prueba producto. Prueba que la regla adoptada en la subfase 0.4 —toda decisión no obvia
agrega un ADR— siga siendo cierta en el árbol, que es lo único que la mantiene viva. Una
regla declarada en un README y no comprobada dura hasta la primera semana con prisa; es la
misma lección que dejó la corrección de 0.2.

Lo que comprueba: numeración sin huecos ni repetidos, las cuatro secciones en cada archivo,
el índice del README completo y sin entradas de más, y que no quede una referencia a un ADR
que no existe.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

ADR = Path(__file__).resolve().parent.parent / "docs" / "adr"
SECCIONES = ("## Contexto", "## Opciones consideradas", "## Decisión", "## Consecuencia")

# `PLANTILLA.md` y `README.md` no son decisiones; el resto tiene que llamarse NNN-algo.md.
ARCHIVOS = sorted(p for p in ADR.glob("[0-9][0-9][0-9]-*.md"))
NUMEROS = [int(p.name[:3]) for p in ARCHIVOS]


def _texto(ruta: Path) -> str:
    return ruta.read_text(encoding="utf-8")


def test_hay_adr() -> None:
    assert ARCHIVOS, f"no hay ningún ADR en {ADR}"


def test_la_numeracion_no_tiene_huecos_ni_repetidos() -> None:
    """Un hueco significa un archivo borrado, y los ADR no se borran: se reemplazan."""
    esperados = list(range(1, len(NUMEROS) + 1))
    assert esperados == NUMEROS, f"numeración irregular: {NUMEROS}"


def test_no_hay_markdown_suelto_sin_numero() -> None:
    sueltos = {p.name for p in ADR.glob("*.md")} - {p.name for p in ARCHIVOS}
    assert sueltos == {"README.md", "PLANTILLA.md"}, (
        f"archivos sin numerar en docs/adr: {sorted(sueltos - {'README.md', 'PLANTILLA.md'})}"
    )


@pytest.mark.parametrize("ruta", ARCHIVOS, ids=lambda p: p.name[:3])
def test_cada_adr_tiene_su_forma(ruta: Path) -> None:
    """Título con el número, estado, fecha y las cuatro secciones del formato."""
    texto = _texto(ruta)
    numero = int(ruta.name[:3])

    assert texto.startswith(f"# ADR {numero:03d} — "), (
        f"{ruta.name} tiene que empezar con `# ADR {numero:03d} — `"
    )
    assert "**Estado:**" in texto, f"{ruta.name} no declara estado"
    assert "**Fecha:**" in texto, f"{ruta.name} no declara fecha"
    for seccion in SECCIONES:
        assert f"\n{seccion}\n" in texto, f"{ruta.name} no tiene la sección `{seccion}`"


@pytest.mark.parametrize("ruta", ARCHIVOS, ids=lambda p: p.name[:3])
def test_las_referencias_cruzadas_existen(ruta: Path) -> None:
    """Una referencia a un ADR inexistente es peor que ninguna: manda a buscar lo que no hay."""
    propio = int(ruta.name[:3])
    citados = {int(n) for n in re.findall(r"ADR (\d{3})", _texto(ruta))} - {propio}
    faltan = citados - set(NUMEROS)
    assert not faltan, f"{ruta.name} cita ADR que no existen: {sorted(faltan)}"


def test_el_indice_del_readme_esta_completo() -> None:
    """El índice es la puerta de entrada: un ADR que no aparece ahí no lo lee nadie."""
    readme = _texto(ADR / "README.md")
    enlazados = {int(n) for n in re.findall(r"\[(\d{3})\]\(\d{3}-[^)]+\.md\)", readme)}

    assert enlazados == set(NUMEROS), (
        f"el índice de docs/adr/README.md no coincide con los archivos. "
        f"Faltan: {sorted(set(NUMEROS) - enlazados)}. De más: {sorted(enlazados - set(NUMEROS))}"
    )
    for ruta in ARCHIVOS:
        assert f"]({ruta.name})" in readme, f"el índice no enlaza a {ruta.name}"
        titulo = _texto(ruta).split("\n", 1)[0].split(" — ", 1)[1]
        assert titulo in readme, (
            f"el índice llama distinto al ADR {ruta.name[:3]}: el archivo se titula «{titulo}»"
        )
