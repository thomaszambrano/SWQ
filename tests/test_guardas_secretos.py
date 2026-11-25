"""Pruebas de las guardas del repositorio contra credenciales.

No prueban producto. Prueban que las guardas siguen en pie, y están escritas
contra los tres huecos concretos que se encontraron el 24 de noviembre de 2026:

- pre-commit sólo tenía `detect-private-key`, que no reconoce un PAT de GitHub.
- CI sólo corría en los push a `main`, así que una rama de trabajo no se
  revisaba hasta abrir el pull request.
- La subfase se había declarado terminada sin que existiera una prueba que
  demostrara que un PAT es rechazado.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

RAIZ = Path(__file__).resolve().parent.parent
SCRIPT = RAIZ / "scripts" / "verificar_gitleaks.py"
CONFIG_PRE_COMMIT = RAIZ / ".pre-commit-config.yaml"
WORKFLOW_CI = RAIZ / ".github" / "workflows" / "ci.yml"

SALTADA = 77


def _cargar(ruta: Path) -> dict[Any, Any]:
    # Las llaves no son todas `str`: en YAML 1.1 la llave `on` de un workflow se
    # interpreta como el booleano True, y PyYAML la devuelve así.
    datos = yaml.safe_load(ruta.read_text(encoding="utf-8"))
    assert isinstance(datos, dict), f"{ruta.name} no es un mapa YAML"
    return datos


def test_gitleaks_rechaza_un_pat_sintetico() -> None:
    """La prueba controlada: un PAT sintético tiene que ser rechazado.

    Corre el mismo script que corre CI.

    En local se salta si no hay gitleaks instalado, porque exigir una
    instalación global para poder correr `pytest` sería peor. **En CI no se
    puede saltar**: un skip y un pase se ven casi iguales en un log verde, y
    una guarda que se degrada a skip sin que nadie se entere es justo cómo
    desaparecen estas verificaciones.
    """
    proceso = subprocess.run(
        [sys.executable, "-I", str(SCRIPT)],
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    salida = proceso.stdout + proceso.stderr

    if proceso.returncode == SALTADA:
        if os.environ.get("CI"):
            pytest.fail(
                "En CI esta prueba no se puede saltar: el workflow tiene que "
                f"instalar gitleaks antes de correr pytest.\n{salida}"
            )
        pytest.skip(f"gitleaks no está disponible en esta máquina.\n{salida}")

    assert proceso.returncode == 0, salida


def test_pre_commit_corre_gitleaks_antes_de_cada_commit() -> None:
    """La guarda local tiene que incluir gitleaks, no sólo `detect-private-key`.

    `detect-private-key` busca bloques PEM. Un PAT de GitHub le pasa por el
    lado, y un PAT es lo que ya se filtró una vez en este proyecto.
    """
    config = _cargar(CONFIG_PRE_COMMIT)
    repos = config.get("repos", [])

    hooks_de_gitleaks = [
        hook["id"]
        for repo in repos
        if "gitleaks" in str(repo.get("repo", ""))
        for hook in repo.get("hooks", [])
    ]

    assert hooks_de_gitleaks, (
        "El pre-commit no declara ningún hook de gitleaks. "
        "detect-private-key no detecta tokens de GitHub."
    )


def test_pre_commit_y_ci_usan_la_misma_version_de_gitleaks() -> None:
    """Dos versiones distintas serían dos guardas distintas.

    Si pre-commit corriera una versión más vieja que CI, un commit podría pasar
    en local y romper en CI, o peor: pasar en local porque esa versión no tiene
    la regla que sí tiene la de CI.
    """
    config = _cargar(CONFIG_PRE_COMMIT)
    revisiones = [
        str(repo.get("rev", ""))
        for repo in config.get("repos", [])
        if "gitleaks" in str(repo.get("repo", ""))
    ]
    assert revisiones, "No hay repo de gitleaks en el pre-commit"

    workflow = _cargar(WORKFLOW_CI)
    version_ci = str(workflow.get("env", {}).get("GITLEAKS_VERSION", ""))
    assert version_ci, "El workflow de CI no declara GITLEAKS_VERSION"

    for revision in revisiones:
        assert revision.lstrip("v") == version_ci.lstrip("v"), (
            f"pre-commit usa gitleaks {revision} y CI usa {version_ci}. Tienen que ser la misma."
        )


def test_todos_los_jobs_que_necesitan_gitleaks_lo_instalan() -> None:
    """El job de Python también lo necesita, o la prueba controlada se saltaría.

    Un `skipped` y un `passed` se ven casi iguales en un log verde. Si el job de
    Python no tiene gitleaks, la prueba controlada se degrada a skip y la guarda
    deja de existir sin que nadie se entere.
    """
    jobs = _cargar(WORKFLOW_CI)["jobs"]
    accion = "./.github/actions/instalar-gitleaks"

    for nombre in ("secretos", "python"):
        usos = [str(paso.get("uses", "")) for paso in jobs[nombre]["steps"]]
        assert accion in usos, f"el job {nombre!r} no instala gitleaks"


def test_ci_corre_en_los_push_de_todas_las_ramas() -> None:
    """Una rama sin pull request abierto también tiene que revisarse.

    Con CI limitado a `main`, el trabajo en una rama queda sin revisar hasta que
    se abre el pull request, que es justo cuando ya hay historial que reescribir
    si apareció un secreto.
    """
    workflow = _cargar(WORKFLOW_CI)
    # Cuidado: en YAML 1.1 la llave `on` se interpreta como el booleano True,
    # que es como la devuelve PyYAML.
    disparadores = workflow.get("on", workflow.get(True))
    assert isinstance(disparadores, dict), "No se pudo leer la sección `on` del workflow"

    assert "push" in disparadores, "CI no corre en los push"
    ramas = (disparadores["push"] or {}).get("branches")

    assert ramas is None or "**" in ramas, (
        f"CI sólo corre en los push de {ramas}. Tiene que correr en todas las ramas."
    )


def test_ci_verifica_la_guarda_antes_de_escanear_el_repositorio() -> None:
    """El orden importa: primero probar que el detector detecta.

    Si el escáner estuviera mal configurado, un escaneo limpio del repositorio
    no significaría nada. Hay que ganarse el derecho a confiar en su silencio.
    """
    pasos = _cargar(WORKFLOW_CI)["jobs"]["secretos"]["steps"]
    comandos = [str(paso.get("run", "")) for paso in pasos]

    indice_prueba = next(
        (i for i, cmd in enumerate(comandos) if "verificar_gitleaks.py" in cmd), None
    )
    indice_escaneo = next((i for i, cmd in enumerate(comandos) if "gitleaks git" in cmd), None)

    assert indice_prueba is not None, "El job de secretos no corre la prueba controlada"
    assert indice_escaneo is not None, "El job de secretos no escanea el repositorio"
    assert indice_prueba < indice_escaneo, (
        "La prueba controlada tiene que correr antes del escaneo del repositorio"
    )
