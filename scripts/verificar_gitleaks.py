#!/usr/bin/env python3
"""Prueba controlada de la guarda de secretos.

Demuestra que gitleaks rechaza un token de acceso personal de GitHub de grano
fino, que es exactamente el tipo de credencial que ya se filtró una vez en este
proyecto.

El token es **sintético y se arma en tiempo de ejecución**: no existe como
literal en ningún archivo del repositorio. Esto no es un detalle de estilo. Un
archivo de prueba que contuviera un token con la forma correcta haría fallar al
escáner sobre este mismo repositorio, y la salida sensata ante eso sería meterlo
en una lista blanca, que es justo la lista donde después se esconde una fuga de
verdad.

La prueba hace tres afirmaciones, y las tres tienen que valer:

1. **Detección.** Un archivo con el token sintético produce salida distinta de
   cero y un hallazgo de la regla `github-fine-grained-pat`.
2. **Especificidad.** El hallazgo es de esa regla y no de otra: si disparara una
   regla de entropía genérica, la prueba no estaría demostrando lo que dice.
3. **Control negativo.** Un archivo inocuo produce salida cero y ningún
   hallazgo. Sin esto, un escáner que marcara todo pasaría la prueba 1 sin
   servir para nada.

Se ejecuta en dos lugares:

- En CI, en el job de secretos, antes de escanear el repositorio. Primero se
  comprueba que el detector detecta; sólo después tiene sentido confiar en su
  silencio.
- En local y en el job de Python, a través de `tests/test_guardas_secretos.py`,
  que en CI no se puede saltar.

Códigos de salida: ``0`` pasa, ``1`` falla, ``77`` no había gitleaks y se salta.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SALTADA = 77
"""Código de salida cuando no hay gitleaks: no es un fallo, es una prueba no corrida."""

REGLA_ESPERADA = "github-fine-grained-pat"

# Alfabeto sin caracteres ambiguos y sin `_`. La regla de gitleaks es
# `github_pat_\w{82}` con entropía mínima 3, así que el relleno tiene que estar
# bien distribuido: un token de 82 caracteres iguales está documentado en
# gitleaks como falso positivo y no lo marcaría.
_ALFABETO = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"

_LARGO_CUERPO = 82
"""Lo que exige la regex. Un carácter menos y no hay coincidencia."""


def token_sintetico() -> str:
    """Arma un token con la forma de un PAT de grano fino, sin azar.

    El recorrido ``i * 17`` sobre un alfabeto de 56 caracteres pasa por todos
    antes de repetir, porque 17 y 56 son coprimos. Da entropía alrededor de 5,8
    bits por carácter, muy por encima del umbral de 3, y es determinista: la
    prueba no cambia de resultado entre corridas ni entre versiones de Python.
    """
    prefijo = "github" + "_pat_"
    cuerpo = "".join(_ALFABETO[(i * 17 + 5) % len(_ALFABETO)] for i in range(_LARGO_CUERPO))
    return prefijo + cuerpo


def encontrar_gitleaks() -> str | None:
    """Busca el binario: variable de entorno, PATH, o la caché de pre-commit."""
    if (ruta := os.environ.get("SWQ_GITLEAKS")) and Path(ruta).is_file():
        return ruta
    if hallado := shutil.which("gitleaks"):
        return hallado
    # pre-commit compila el hook de gitleaks y lo deja en su caché. Si alguien
    # ya instaló el hook, no hace falta instalar nada más para correr la prueba.
    cache = Path(os.environ.get("PRE_COMMIT_HOME") or Path.home() / ".cache" / "pre-commit")
    for candidato in sorted(cache.glob("repo*/golangenv-*/bin/gitleaks")):
        if candidato.is_file():
            return str(candidato)
    return None


def _escanear(gitleaks: str, directorio: Path) -> tuple[int, list[dict[str, object]]]:
    """Corre `gitleaks dir` y devuelve el código de salida y los hallazgos."""
    informe = directorio / "informe-gitleaks.json"
    proceso = subprocess.run(
        [
            gitleaks,
            "dir",
            "--no-banner",
            "--redact",
            "--report-format",
            "json",
            "--report-path",
            str(informe),
            str(directorio),
        ],
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    if not informe.is_file():
        return proceso.returncode, []
    contenido = informe.read_text(encoding="utf-8").strip()
    hallazgos: list[dict[str, object]] = json.loads(contenido) if contenido else []
    return proceso.returncode, hallazgos


def verificar(gitleaks: str) -> list[str]:
    """Corre las tres afirmaciones. Devuelve la lista de fallos, vacía si pasa."""
    fallos: list[str] = []

    with tempfile.TemporaryDirectory(prefix="swq-guarda-secretos-") as crudo:
        # Fuera del repositorio a propósito: el archivo con el token sintético
        # no debe existir nunca dentro del árbol de trabajo.
        temporal = Path(crudo)

        con_token = temporal / "con_token"
        con_token.mkdir()
        (con_token / "configuracion.py").write_text(
            f'TOKEN_DE_PRUEBA = "{token_sintetico()}"\n', encoding="utf-8"
        )

        codigo, hallazgos = _escanear(gitleaks, con_token)
        reglas = sorted({str(h.get("RuleID", "")) for h in hallazgos})

        if codigo == 0 or not hallazgos:
            fallos.append(
                f"1. Detección: gitleaks no rechazó un PAT sintético (salida {codigo}, "
                f"{len(hallazgos)} hallazgos). La guarda no está deteniendo nada."
            )
        elif REGLA_ESPERADA not in reglas:
            fallos.append(
                f"2. Especificidad: se esperaba la regla {REGLA_ESPERADA!r} "
                f"y dispararon {reglas}. El PAT se está detectando por otro motivo."
            )

        inocuo = temporal / "inocuo"
        inocuo.mkdir()
        (inocuo / "calculo.py").write_text(
            "def sumar(a: int, b: int) -> int:\n    return a + b\n", encoding="utf-8"
        )

        codigo_inocuo, hallazgos_inocuos = _escanear(gitleaks, inocuo)
        if codigo_inocuo != 0 or hallazgos_inocuos:
            fallos.append(
                "3. Control negativo: gitleaks marcó un archivo inocuo "
                f"(salida {codigo_inocuo}, {len(hallazgos_inocuos)} hallazgos). "
                "Un escáner que marca todo no demuestra nada."
            )

    return fallos


def main() -> int:
    gitleaks = encontrar_gitleaks()
    if gitleaks is None:
        print(
            "SALTADA: no se encontró gitleaks.\n"
            "  - En CI siempre está: los dos jobs lo instalan antes de correr esto.\n"
            "  - En local: `uvx pre-commit install-hooks` lo compila, o apunte\n"
            "    la variable SWQ_GITLEAKS a un binario.",
        )
        return SALTADA

    version = subprocess.run(
        [gitleaks, "version"], capture_output=True, text=True, check=False
    ).stdout.strip()
    print(f"gitleaks {version or '(versión desconocida)'} en {gitleaks}")

    fallos = verificar(gitleaks)
    if fallos:
        print("\nLA GUARDA DE SECRETOS NO PASÓ:\n")
        for fallo in fallos:
            print(f"  ✗ {fallo}")
        return 1

    print(
        "\nLa guarda de secretos pasa las tres afirmaciones:\n"
        "  ✓ detecta un PAT de grano fino sintético\n"
        f"  ✓ lo detecta por la regla {REGLA_ESPERADA}, no por entropía genérica\n"
        "  ✓ no marca un archivo inocuo"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
