"""El arnés desde la línea de comandos.

    python -m swq_detector.harness evaluar corridas/nocturno-01
    python -m swq_detector.harness evaluar corridas/nocturno-01 --json
    python -m swq_detector.harness acuerdo etiquetas/nocturno-01-ana.json \\
        etiquetas/nocturno-01-beto.json
    python -m swq_detector.harness reproducir anotacion.json corridas/simulada-02 \\
        --latencia-ms 400 --pierde 3 --falsa-alarma-ms 95000 --ciego 120000:180000
    python -m swq_detector.harness sensibilidad corridas/nocturno-01
    python -m swq_detector.harness etiquetar marcas/nocturno-01-ana.txt anotacion.json

Existe para que medir una corrida no requiera escribir Python. El código de salida es 1
cuando la corrida no se pudo leer, y **0 aunque las métricas salgan mal**: el arnés reporta,
no aprueba. Qué tasa es aceptable es una decisión de producto que no vive en un exit code.

`sensibilidad` responde la pregunta que `evaluar` sólo podía declarar: cuánto de la tasa
que acaba de imprimir la decide la tolerancia elegida a ojo del ADR 019.

`etiquetar` es la punta de arriba: la hoja de marcas que escribió una persona se convierte
en la anotación con la que se mide, derivando los episodios y el PERCLOS por regla
(`docs/ETIQUETADO.md`, ADR 022). La hoja es lo que se versiona; la anotación se regenera.

`reproducir` es la otra punta: una anotación y un equipo simulado producen la carpeta de
corrida que `evaluar` mide. No es un resultado de detección y la salida lo dice (ADR 012).
"""

import sys
from argparse import ArgumentParser, ArgumentTypeError, Namespace
from datetime import datetime
from pathlib import Path

from .acuerdo import SOLAPE_MINIMO, comparar_anotaciones
from .archivos import (
    ANOTACION,
    EVENTOS,
    MANIFIESTO,
    CorridaInvalida,
    cargar_anotacion,
    cargar_corrida,
    guardar_corrida,
)
from .etiquetado import EtiquetadoInvalido, anotacion_de_hoja, cargar_hoja
from .libreto import INICIO_POR_OMISION, LATIDO_MS, Fidelidad, LibretoInvalido, reproducir
from .metricas import TOLERANCIA_MS
from .reporte import evaluar
from .sensibilidad import TOLERANCIAS, barrido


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


def _sensibilidad(args: Namespace) -> int:
    print(barrido(cargar_corrida(args.carpeta), tuple(args.tolerancia_ms)).a_markdown(), end="")
    return 0


def _etiquetar(args: Namespace) -> int:
    hoja = cargar_hoja(args.marcas)
    anotacion = anotacion_de_hoja(hoja)
    args.anotacion.parent.mkdir(parents=True, exist_ok=True)
    args.anotacion.write_text(anotacion.model_dump_json(indent=2) + "\n", encoding="utf-8")
    perclos = f"{len(anotacion.perclos)} ventanas de PERCLOS"
    print(
        f"{args.anotacion}: {len(anotacion.episodios)} episodios y {perclos}, "
        f"de `{hoja.etiquetador}` con umbral de cierre de {hoja.umbral_cierre_ms} ms"
    )
    return 0


def _acuerdo(args: Namespace) -> int:
    acuerdo = comparar_anotaciones(
        cargar_anotacion(args.uno), cargar_anotacion(args.otro), args.solape_minimo
    )
    print(acuerdo.a_markdown(), end="")
    return 0


def _tramo(texto: str) -> tuple[int, int]:
    """`120000:180000` → `(120000, 180000)`. Un tramo ciego se escribe con sus dos puntas."""
    partes = texto.split(":")
    if len(partes) != 2 or not all(parte.strip().isdigit() for parte in partes):
        raise ArgumentTypeError(f"`{texto}` no es un tramo `inicio_ms:fin_ms` de dos enteros")
    return int(partes[0]), int(partes[1])


def _reproducir(args: Namespace) -> int:
    corrida = reproducir(
        cargar_anotacion(args.anotacion),
        fidelidad=Fidelidad(
            latencia_ms=args.latencia_ms,
            pierde=tuple(args.pierde),
            duplica=tuple(args.duplica),
            falsas_alarmas_ms=tuple(args.falsa_alarma_ms),
            ciego=tuple(args.ciego),
            error_perclos=args.error_perclos,
            reporta_perclos=not args.sin_perclos,
        ),
        inicio_del_clip=args.inicio,
        tolerancia_ms=args.tolerancia_ms,
        latido_cada_ms=args.latido_cada_ms,
    )
    guardar_corrida(corrida, args.carpeta)
    print(f"{args.carpeta}: {len(corrida.eventos)} eventos de `{corrida.procedencia}`")
    print(
        f"(procedencia `{corrida.procedencia}`: esto no es un resultado de detección, "
        "sirve para probar el arnés y el camino del dato)",
        file=sys.stderr,
    )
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

    barre = ordenes.add_parser(
        "sensibilidad", help="cuánto cambian las cifras si cambia la tolerancia del ADR 019"
    )
    barre.add_argument(
        "carpeta", type=Path, help=f"carpeta con {MANIFIESTO}, {ANOTACION} y {EVENTOS}"
    )
    barre.add_argument(
        "--tolerancia-ms",
        type=int,
        nargs="*",
        default=list(TOLERANCIAS),
        metavar="MS",
        help=f"las tolerancias del barrido (por omisión {', '.join(str(t) for t in TOLERANCIAS)})",
    )
    barre.set_defaults(funcion=_sensibilidad)

    etiquetar = ordenes.add_parser(
        "etiquetar", help="convierte una hoja de marcas en la anotación que mide el arnés"
    )
    etiquetar.add_argument("marcas", type=Path, help="la hoja de marcas (ver docs/ETIQUETADO.md)")
    etiquetar.add_argument("anotacion", type=Path, help=f"destino, normalmente un `{ANOTACION}`")
    etiquetar.set_defaults(funcion=_etiquetar)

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

    tocar = ordenes.add_parser(
        "reproducir", help="produce una carpeta de corrida con el equipo simulado"
    )
    tocar.add_argument("anotacion", type=Path, help=f"el `{ANOTACION}` del clip")
    tocar.add_argument("carpeta", type=Path, help="carpeta destino, se crea si no existe")
    tocar.add_argument("--latencia-ms", type=int, default=0, help="desfase de cada detección")
    tocar.add_argument(
        "--pierde", type=int, nargs="*", default=[], metavar="N", help="episodios no detectados"
    )
    tocar.add_argument(
        "--duplica",
        type=int,
        nargs="*",
        default=[],
        metavar="N",
        help="episodios con un segundo evento adentro",
    )
    tocar.add_argument(
        "--falsa-alarma-ms",
        type=int,
        nargs="*",
        default=[],
        metavar="MS",
        help="offsets con una detección que ningún episodio respalda",
    )
    tocar.add_argument(
        "--ciego",
        type=_tramo,
        nargs="*",
        default=[],
        metavar="INI:FIN",
        help="tramos sin monitoreo confiable",
    )
    tocar.add_argument("--error-perclos", type=float, default=0.0)
    tocar.add_argument(
        "--sin-perclos",
        action="store_true",
        help="el detector no entrega ventanas de PERCLOS",
    )
    tocar.add_argument("--latido-cada-ms", type=int, default=LATIDO_MS)
    tocar.add_argument("--tolerancia-ms", type=int, default=TOLERANCIA_MS)
    tocar.add_argument(
        "--inicio",
        type=datetime.fromisoformat,
        default=INICIO_POR_OMISION,
        help="hora de pared de t=0 del clip (ISO 8601)",
    )
    tocar.set_defaults(funcion=_reproducir)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    try:
        resultado: int = args.funcion(args)
    except (CorridaInvalida, EtiquetadoInvalido, LibretoInvalido) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    except ValueError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return resultado


if __name__ == "__main__":
    raise SystemExit(main())
