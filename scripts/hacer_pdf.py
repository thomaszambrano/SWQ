#!/usr/bin/env python3
"""Convierte un documento de `docs/` en un PDF imprimible.

Existe porque hay documentos que se usan **lejos del computador**: la hoja de campo de la
grabación se lee con la cámara encendida y las manos ocupadas, y un Markdown en una pestaña
no sirve ahí. El PDF es un artefacto derivado, está en `.gitignore` y se regenera; la fuente
sigue siendo el `.md`, que es lo que se versiona y lo que se revisa en un diff.

Sólo biblioteca estándar, como todo en `scripts/`: esto corre antes de que exista un entorno
con dependencias. Lo pesado lo hacen dos herramientas que ya están en la máquina —`pandoc`
para el Markdown y Chrome en modo headless para imprimir—, así que no hay que instalar una
cadena de LaTeX ni compilar nada.

    python3 scripts/hacer_pdf.py docs/GRABACION_PASO_A_PASO.md

Sin segundo argumento, el PDF queda en la raíz del repositorio con el mismo nombre, que es
donde ya vive `ARQUITECTURA.pdf`.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent

NAVEGADORES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
"""Cualquier Chromium imprime igual. Se toma el primero que exista."""

HOJA_DE_ESTILO = """
@page { size: letter; margin: 18mm 16mm 16mm 16mm; }

html { font-size: 10.5pt; }
body {
  font-family: -apple-system, "Helvetica Neue", Helvetica, Arial, sans-serif;
  line-height: 1.5;
  color: #15181c;
  max-width: none;
  margin: 0;
}

/* Pandoc antepone un bloque de título sacado del nombre del archivo. El documento ya
   trae el suyo en la primera línea, y dos títulos seguidos se leen como un error. */
header#title-block-header { display: none; }

h1 { font-size: 1.9rem; margin: 0 0 .6rem; letter-spacing: -.01em; }
h2 {
  font-size: 1.25rem;
  margin: 1.8rem 0 .5rem;
  padding-top: .5rem;
  border-top: 1.5pt solid #15181c;
  /* Un paso del instructivo no se parte entre dos hojas si se puede evitar:
     leer "graba cuatro minutos" en una página y qué hacer en la siguiente es
     exactamente cómo se arruina una toma. */
  break-after: avoid;
  break-inside: avoid;
}
h3 {
  font-size: 1.05rem;
  margin: 1.2rem 0 .4rem;
  break-after: avoid;
  break-inside: avoid;
}

p, ul, ol, table { margin: .5rem 0; }
li { margin: .15rem 0; }

code {
  font-family: "SF Mono", Menlo, Consolas, monospace;
  font-size: .86em;
  background: #f1f2f4;
  padding: .1em .3em;
  border-radius: 3px;
}
pre {
  background: #f6f7f8;
  border: .5pt solid #d6d9dd;
  border-left: 2.5pt solid #15181c;
  border-radius: 3px;
  padding: .55rem .7rem;
  /* Un comando cortado a la mitad por un salto de página se copia mal. */
  break-inside: avoid;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}
pre code { background: none; padding: 0; font-size: .82em; line-height: 1.45; }

table { border-collapse: collapse; width: 100%; font-size: .9em; break-inside: avoid; }
th, td { border: .5pt solid #c9ccd1; padding: .3rem .45rem; text-align: left; vertical-align: top; }
th { background: #f1f2f4; font-weight: 600; }

blockquote { margin: .6rem 0; padding-left: .8rem; border-left: 2pt solid #c9ccd1; color: #4a4f57; }
hr { border: 0; border-top: .5pt solid #d6d9dd; margin: 1.4rem 0; }
a { color: #15181c; text-decoration: underline; text-decoration-color: #a8adb5; }

/* Las casillas de verificación se marcan a mano en el papel, así que tienen que
   existir como un cuadro visible y no como un punto de lista. */
ul.task-list { list-style: none; padding-left: .2rem; }
ul.task-list > li { margin: .3rem 0; }
ul.task-list input[type="checkbox"] { display: none; }
ul.task-list > li::before {
  content: "";
  display: inline-block;
  width: .78em;
  height: .78em;
  margin-right: .5em;
  border: .9pt solid #15181c;
  border-radius: 2px;
  vertical-align: baseline;
}
"""


def main(argv: list[str] | None = None) -> int:
    analizador = argparse.ArgumentParser(description=__doc__)
    analizador.add_argument("fuente", type=Path, help="el documento Markdown")
    analizador.add_argument("salida", type=Path, nargs="?", help="el PDF; por defecto, la raíz")
    args = analizador.parse_args(argv)

    fuente: Path = args.fuente
    if not fuente.is_file():
        return _error(f"no existe: {fuente}")
    salida: Path = args.salida or RAIZ / f"{fuente.stem}.pdf"

    pandoc = shutil.which("pandoc")
    if pandoc is None:
        return _error("falta pandoc: brew install pandoc")
    navegador = next((ruta for ruta in NAVEGADORES if Path(ruta).exists()), None)
    if navegador is None:
        return _error("falta un navegador Chromium para imprimir (Chrome, Edge, Brave)")

    with tempfile.TemporaryDirectory() as temporal:
        html = Path(temporal) / "doc.html"
        css = Path(temporal) / "estilo.css"
        css.write_text(HOJA_DE_ESTILO, encoding="utf-8")
        _correr(
            [
                pandoc,
                str(fuente),
                "--from=gfm",
                "--to=html5",
                "--standalone",
                f"--css={css}",
                "--embed-resources",
                f"--metadata=title:{fuente.stem}",
                f"--output={html}",
            ]
        )
        # `--print-to-pdf` necesita un perfil propio: con el que usa el navegador del día
        # a día, una ventana abierta hace que Chrome se niegue a arrancar headless.
        _correr(
            [
                navegador,
                "--headless=new",
                "--disable-gpu",
                f"--user-data-dir={Path(temporal) / 'perfil'}",
                "--no-pdf-header-footer",
                f"--print-to-pdf={salida}",
                html.as_uri(),
            ]
        )

    if not salida.is_file():
        return _error(f"el navegador no escribió {salida}")
    print(f"{salida}  ({salida.stat().st_size // 1024} KB)")
    return 0


def _correr(orden: list[str]) -> None:
    resultado = subprocess.run(orden, capture_output=True, text=True, check=False)
    if resultado.returncode != 0:
        detalle = (resultado.stderr or resultado.stdout).strip()
        raise SystemExit(f"{Path(orden[0]).name} falló ({resultado.returncode}):\n{detalle}")


def _error(mensaje: str) -> int:
    print(mensaje, file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
