"""El arnés desde la línea de comandos.

    python -m swq_detector.harness evaluar corridas/nocturno-01
    python -m swq_detector.harness evaluar corridas/nocturno-01 --json
    python -m swq_detector.harness acuerdo etiquetas/nocturno-01-ana.json \\
        etiquetas/nocturno-01-beto.json

Existe para que medir una corrida no requiera escribir Python. El código de salida es 1
cuando la corrida no se pudo leer, y **0 aunque las métricas salgan mal**: el arnés reporta,
no aprueba. Qué tasa es aceptable es una decisión de producto que no vive en un exit code.
"""

import sys
from argparse import ArgumentParser, Namespace
from pathlib import Path

from .acuerdo import SOLAPE_MINIMO, comparar_anotaciones
from .archivos import (
    ANOTACION,
    EVENTOS,
    MANIFIESTO,
    CorridaInvalida,
    cargar_anotacion,
    cargar_corrida,
)
from .reporte import evaluar


def _evaluar(args: Namespace) -> int:
    reporte = evaluar(cargar_corrida(args.carpeta))
    print(reporte.a_json() if args.json else reporte.a_markdown(), end="")
    if not args.json and not reporte.cuenta_como_resultado_de_deteccion:
        # Repetido en stderr a propósito: el markdown se redirige a un archivo y el aviso del
        # ADR 012 se queda en el archivo que nadie vuelve a abrir.
        print(
            f"\n(procedencia `{reporte.procedencia}`: esto no es un resultado de detección)",
            file=sys.stderr,
        )
    return 0


def _acuerdo(args: Namespace) -> int:
    acuerdo = comparar_anotaciones(
        cargar_anotacion(args.uno), cargar_anotacion(args.otro), args.solape_minimo
    )
    print(acuerdo.a_markdown(), end="")
    return 0


def construir_parser() -> ArgumentParser:
    parser = ArgumentParser(prog="python -m swq_detector.harness", description=__doc__)
    ordenes = parser.add_subparsers(dest="orden", required=True)

    medir = ordenes.add_parser("evaluar", help="mide una carpeta de corrida contra su anotación")
    medir.add_argument(
        "carpeta",
        type=Path,
        help=f"carpeta con {MANIFIESTO}, {ANOTACION} y {EVENTOS}",
    )
    medir.add_argument("--json", action="store_true", help="salida JSON en vez de Markdown")
    medir.set_defaults(funcion=_evaluar)

    acuerdo = ordenes.add_parser("acuerdo", help="compara dos etiquetados del mismo clip")
    acuerdo.add_argument("uno", type=Path)
    acuerdo.add_argument("otro", type=Path)
    acuerdo.add_argument(
        "--solape-minimo",
        type=float,
        default=SOLAPE_MINIMO,
        help=f"IoU mínimo para considerar dos marcas el mismo hecho (por omisión {SOLAPE_MINIMO})",
    )
    acuerdo.set_defaults(funcion=_acuerdo)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    try:
        resultado: int = args.funcion(args)
    except CorridaInvalida as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return resultado


if __name__ == "__main__":
    raise SystemExit(main())
