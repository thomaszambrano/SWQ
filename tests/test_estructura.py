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


# ------------------------------------------------------------- el workspace de TypeScript

LOCKFILE = RAIZ / "pnpm-lock.yaml"
WORKSPACE = RAIZ / "pnpm-workspace.yaml"


def _importers_del_lockfile(lockfile: Path | None = None) -> list[str]:
    """Las claves de primer nivel bajo `importers:`. Sin pyyaml: son dos niveles de sangría.

    Se lee a mano a propósito. La alternativa es agregar una dependencia de YAML a la raíz
    para una guarda de estructura, y el formato que se inspecciona es el de pnpm, que esta
    guarda existe justamente para no dar por supuesto.

    El lockfile trae **dos** documentos YAML —el del propio pnpm y el del workspace—, cada
    uno con su `importers:`, así que se recorren todos y no sólo el primero.
    """
    importers: list[str] = []
    dentro = False
    for linea in (lockfile or LOCKFILE).read_text(encoding="utf-8").splitlines():
        if linea.rstrip() == "importers:":
            dentro = True
            continue
        if linea and not linea.startswith(" "):
            dentro = False
            continue
        if not dentro:
            continue
        if linea.startswith("  ") and not linea.startswith("   ") and linea.rstrip().endswith(":"):
            importers.append(linea.strip().removesuffix(":").strip("'\""))
    return importers


def test_cada_importer_del_lockfile_tiene_su_package_json() -> None:
    """CI estuvo rojo dos commits por un `importers["console"]` de una carpeta que no existe.

    `pnpm install --frozen-lockfile` se niega cuando el lockfile recuerda un paquete del
    workspace que ya no está, y el error sale en el trabajo de TypeScript, lejos de donde se
    originó. Un `pnpm install --lockfile-only` no lo arregla: da el lockfile por actualizado
    y hace falta `--force` para que pode el importer muerto. Esto lo atrapa en el trabajo de
    Python, que corre primero y es el que la gente mira.
    """
    huerfanos = [
        importer
        for importer in _importers_del_lockfile()
        if importer != "." and not (RAIZ / importer / "package.json").is_file()
    ]
    assert not huerfanos, (
        f"el lockfile recuerda paquetes del workspace que ya no existen: {huerfanos}. "
        "Se podan con `pnpm install --lockfile-only --force`"
    )


def test_cada_paquete_del_workspace_esta_en_el_lockfile() -> None:
    """El otro lado: una carpeta listada en `pnpm-workspace.yaml` y ausente del lockfile."""
    declarados = [
        linea.strip().removeprefix("-").strip().strip("'\"")
        for linea in WORKSPACE.read_text(encoding="utf-8").splitlines()
        if linea.strip().startswith("- ")
    ]
    importers = set(_importers_del_lockfile())
    sin_resolver = [
        paquete for paquete in declarados if "*" not in paquete and paquete not in importers
    ]
    assert not sin_resolver, (
        f"paquetes del workspace que el lockfile no resolvió: {sin_resolver}. "
        "Se agregan con `pnpm install --lockfile-only`"
    )


def test_la_guarda_del_lockfile_ve_los_dos_documentos_del_archivo(tmp_path: Path) -> None:
    """La guarda sólo sirve si lee el documento correcto, y pnpm escribe dos.

    El primero es el del gestor de paquetes y su `importers:` tiene una sola entrada, `.`.
    Un parser que se quede con el primero da la lista vacía y pasa siempre, que es la peor
    forma de fallar para una guarda.
    """
    lockfile = tmp_path / "pnpm-lock.yaml"
    lockfile.write_text(
        "---\nlockfileVersion: '9.0'\n\nimporters:\n\n  .:\n    configDependencies: {}\n"
        "\npackages:\n\n  'algo@1.0.0':\n    resolution: {integrity: sha512-xx}\n"
        "---\nimporters:\n\n  .:\n    devDependencies: {}\n\n  console:\n    {}\n"
        "\n  contracts/ts:\n    devDependencies: {}\n",
        encoding="utf-8",
    )
    assert _importers_del_lockfile(lockfile) == [".", ".", "console", "contracts/ts"]


# ---------------------------------------------------------- los nombres de las pruebas

CARPETAS_DE_PRUEBAS = tuple(
    carpeta
    for carpeta in (RAIZ / "tests", *(RAIZ / p / "tests" for p in PAQUETES))
    if carpeta.is_dir()
)


def _modulos_de_prueba() -> list[Path]:
    return [
        archivo
        for carpeta in CARPETAS_DE_PRUEBAS
        for archivo in sorted(carpeta.glob("*.py"))
        if archivo.name != "__init__.py"
    ]


def _nombre_importable(archivo: Path) -> str:
    """El nombre con el que Python va a importar ese archivo.

    Es el mismo cálculo que hacen pytest y mypy: se sube mientras haya `__init__.py`, y lo
    recorrido se vuelve el camino con puntos. Un `tests/` sin `__init__.py` deja a su
    `conftest.py` llamándose `conftest`; uno con `__init__.py`, `tests.conftest`.
    """
    partes = [archivo.stem]
    carpeta = archivo.parent
    while (carpeta / "__init__.py").is_file():
        partes.insert(0, carpeta.name)
        carpeta = carpeta.parent
    return ".".join(partes)


def test_ningun_modulo_de_prueba_se_llama_igual_que_otro() -> None:
    """Dos módulos de prueba con el mismo nombre importable se tapan entre sí.

    pytest importa cada prueba por su nombre de módulo, así que `detector/tests/test_x.py` y
    `contracts/tests/test_x.py` competirían por el nombre `test_x`: la segunda se cae con un
    error de importación, o —peor, según el orden— una de las dos simplemente no corre y la
    suite sigue en verde.

    Esto incluye los `conftest.py`, y ahí la regla se cobra de otra forma: mypy no tolera
    dos módulos llamados igual y **detiene la verificación de tipos del repositorio entero**
    cuando los encuentra. Por eso `platform/tests/` es un paquete y las demás carpetas de
    pruebas no: su `conftest` se llama `tests.conftest` y no choca con el del detector. No
    es una inconsistencia que convenga "arreglar" igualando las carpetas; igualarlas vuelve
    a poner dos `conftest` en la misma bolsa.
    """
    por_nombre: dict[str, list[str]] = {}
    for archivo in _modulos_de_prueba():
        por_nombre.setdefault(_nombre_importable(archivo), []).append(
            str(archivo.relative_to(RAIZ))
        )
    repetidos = {nombre: rutas for nombre, rutas in por_nombre.items() if len(rutas) > 1}
    assert not repetidos, f"módulos de prueba con el mismo nombre: {repetidos}"


def test_un_paquete_de_pruebas_importa_a_sus_hermanos_por_lo_relativo() -> None:
    """La contracara de volver paquete una carpeta de pruebas.

    Adentro de un paquete, `import filas` no encuentra nada: el módulo es `tests.filas`. El
    error aparece al correr, no al escribir, así que se comprueba acá.
    """
    sueltos: list[str] = []
    for archivo in _modulos_de_prueba():
        if not (archivo.parent / "__init__.py").is_file():
            continue
        hermanos = {otro.stem for otro in archivo.parent.glob("*.py")} - {archivo.stem}
        for hermano in hermanos:
            if f"\nimport {hermano}\n" in archivo.read_text(encoding="utf-8"):
                sueltos.append(f"{archivo.relative_to(RAIZ)}: import {hermano}")
    assert not sueltos, f"imports absolutos de un hermano dentro de un paquete: {sueltos}"
