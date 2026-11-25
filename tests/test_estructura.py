"""Guardas del repositorio.

No prueban código de producto: prueban que la estructura y las exclusiones siguen en pie.
El proyecto anterior terminó con cuatro `.env` y una llave `.pem` sueltos en la carpeta de
trabajo, y nadie se enteró hasta mucho después. Esto falla el build el día que alguien
quite una exclusión sin darse cuenta.
"""

from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

PAQUETES = ("contracts", "detector", "platform", "simulator")
CARPETAS = (*PAQUETES, "console", "device", "docs", "docs/adr", "scripts")

# Patrones que el .gitignore tiene que seguir excluyendo, pase lo que pase.
EXCLUSIONES = (".env", "*.pem", "*.key", "data/", "*.mp4", "*.tflite", "*.onnx")


def test_las_carpetas_del_monorepo_existen() -> None:
    faltan = [c for c in CARPETAS if not (RAIZ / c).is_dir()]
    assert not faltan, f"faltan carpetas del monorepo: {faltan}"


def test_cada_carpeta_declara_que_vive_en_ella() -> None:
    """Un README por carpeta: evita que nadie tenga que adivinar dónde va lo que escribe."""
    sin_readme = [c for c in CARPETAS if not (RAIZ / c / "README.md").is_file()]
    assert not sin_readme, f"carpetas sin README: {sin_readme}"


def test_cada_paquete_de_python_es_instalable() -> None:
    sin_pyproject = [p for p in PAQUETES if not (RAIZ / p / "pyproject.toml").is_file()]
    assert not sin_pyproject, f"paquetes sin pyproject.toml: {sin_pyproject}"


def test_el_gitignore_sigue_excluyendo_los_secretos() -> None:
    lineas = {
        linea.strip() for linea in (RAIZ / ".gitignore").read_text(encoding="utf-8").splitlines()
    }
    faltan = [patron for patron in EXCLUSIONES if patron not in lineas]
    assert not faltan, f"el .gitignore dejó de excluir: {faltan}"
