"""El formato en disco, el CLI, y la corrida de regresión que está fija en el repositorio.

La prueba que más vale de este archivo es `test_la_corrida_sintetica_da_el_reporte_fijado`:
compara el Markdown completo contra un archivo guardado. Cualquier cambio en cualquier
métrica, en cualquier aviso o en cualquier formato aparece ahí como un diff, incluido el
cambio que alguien hace sin querer mientras arregla otra cosa. Las demás pruebas dicen que
una métrica da lo que se espera; ésta dice que **nada más** cambió.

Si el diff es correcto, se regenera el archivo a propósito y se revisa el diff en el commit.
Esa fricción es el punto: una cifra publicada no debería poder moverse sin que se note.
"""

import json
import sys
from pathlib import Path

import pytest

from swq_contracts import MonitoringState
from swq_detector.harness import (
    ANOTACION,
    EVENTOS,
    MANIFIESTO,
    Anotacion,
    Corrida,
    CorridaInvalida,
    Episodio,
    Procedencia,
    TipoEpisodio,
    cargar_anotacion,
    cargar_corrida,
    cargar_eventos,
    evaluar,
    guardar_corrida,
)
from swq_detector.harness.__main__ import main

from conftest import DETECTOR, INICIO, UMBRALES, Fabrica

CORRIDAS = Path(__file__).parent / "corridas"
SINTETICA = CORRIDAS / "sintetica-01"
REPORTE_FIJADO = CORRIDAS / "sintetica-01.reporte.md"


# ------------------------------------------------------- la corrida fija de regresión


def test_la_corrida_sintetica_se_puede_leer_del_repositorio() -> None:
    corrida = cargar_corrida(SINTETICA)
    assert corrida.anotacion.clip_id == "sintetica-01"
    assert len(corrida.eventos) == 8
    assert corrida.procedencia is Procedencia.SINTETICO


def test_la_corrida_sintetica_da_el_reporte_fijado() -> None:
    """El Markdown completo, carácter por carácter. Ver el encabezado del módulo."""
    reporte = evaluar(cargar_corrida(SINTETICA))
    assert reporte.a_markdown() == REPORTE_FIJADO.read_text(encoding="utf-8")


def test_la_corrida_sintetica_no_cuenta_como_resultado_de_deteccion() -> None:
    """Es sintética: el ADR 012 dice que no se puede citar, y el reporte abre diciéndolo."""
    reporte = evaluar(cargar_corrida(SINTETICA))
    assert not reporte.cuenta_como_resultado_de_deteccion
    assert "no cuenta como resultado de detección" in REPORTE_FIJADO.read_text(encoding="utf-8")


# ------------------------------------------------------------------- ida y vuelta


def test_una_corrida_guardada_se_vuelve_a_leer_igual(fabrica: Fabrica, tmp_path: Path) -> None:
    original = _corrida(fabrica.cierre(10_200), fabrica.mirada(40_000))
    guardar_corrida(original, tmp_path / "corrida")
    assert cargar_corrida(tmp_path / "corrida") == original


def test_guardar_deja_las_tres_piezas_separadas(fabrica: Fabrica, tmp_path: Path) -> None:
    """La anotación se puede volver a etiquetar sin tocar los eventos, y al revés."""
    guardar_corrida(_corrida(fabrica.cierre(10_200)), tmp_path / "corrida")
    assert {archivo.name for archivo in (tmp_path / "corrida").iterdir()} == {
        MANIFIESTO,
        ANOTACION,
        EVENTOS,
    }


def test_el_manifiesto_no_lleva_la_anotacion_ni_los_eventos(
    fabrica: Fabrica, tmp_path: Path
) -> None:
    guardar_corrida(_corrida(fabrica.cierre(10_200)), tmp_path / "corrida")
    manifiesto = json.loads((tmp_path / "corrida" / MANIFIESTO).read_text())
    assert "anotacion" not in manifiesto
    assert "eventos" not in manifiesto
    assert manifiesto["procedencia"] == "clip_real"


def test_un_evento_por_linea(fabrica: Fabrica, tmp_path: Path) -> None:
    corrida = _corrida(fabrica.cierre(10_200), fabrica.mirada(40_000), fabrica.somnolencia(60_000))
    guardar_corrida(corrida, tmp_path / "corrida")
    lineas = (tmp_path / "corrida" / EVENTOS).read_text().splitlines()
    assert len(lineas) == 3


# ------------------------------------------------------------ lo que se niega a leer


def test_una_carpeta_sin_manifiesto_no_es_una_corrida(tmp_path: Path) -> None:
    with pytest.raises(CorridaInvalida, match=MANIFIESTO):
        cargar_corrida(tmp_path)


def test_una_carpeta_sin_anotacion_tampoco(fabrica: Fabrica, tmp_path: Path) -> None:
    guardar_corrida(_corrida(fabrica.cierre(10_200)), tmp_path / "corrida")
    (tmp_path / "corrida" / ANOTACION).unlink()
    with pytest.raises(CorridaInvalida, match=ANOTACION):
        cargar_corrida(tmp_path / "corrida")


def test_un_manifiesto_que_no_es_json_lo_dice(tmp_path: Path) -> None:
    tmp_path.joinpath(MANIFIESTO).write_text("{no es json")
    with pytest.raises(CorridaInvalida, match="no es JSON"):
        cargar_corrida(tmp_path)


def test_un_manifiesto_con_la_anotacion_adentro_se_rechaza(
    fabrica: Fabrica, tmp_path: Path
) -> None:
    """Las piezas tienen dueños distintos: meterlas juntas impide reemplazar una sola."""
    guardar_corrida(_corrida(fabrica.cierre(10_200)), tmp_path / "corrida")
    archivo = tmp_path / "corrida" / MANIFIESTO
    manifiesto = json.loads(archivo.read_text())
    archivo.write_text(json.dumps(manifiesto | {"anotacion": {}}))
    with pytest.raises(CorridaInvalida, match="en sus propios archivos"):
        cargar_corrida(tmp_path / "corrida")


def test_una_anotacion_invalida_dice_cual_archivo(fabrica: Fabrica, tmp_path: Path) -> None:
    guardar_corrida(_corrida(fabrica.cierre(10_200)), tmp_path / "corrida")
    (tmp_path / "corrida" / ANOTACION).write_text('{"clip_id": "x", "fps": 0.0}')
    with pytest.raises(CorridaInvalida, match=ANOTACION):
        cargar_corrida(tmp_path / "corrida")


def test_una_corrida_inconsistente_falla_al_cargarse(fabrica: Fabrica, tmp_path: Path) -> None:
    """Las verificaciones hostiles de `Corrida` también corren al leer de disco."""
    guardar_corrida(_corrida(fabrica.cierre(10_200)), tmp_path / "corrida")
    archivo = tmp_path / "corrida" / MANIFIESTO
    manifiesto = json.loads(archivo.read_text())
    archivo.write_text(json.dumps(manifiesto | {"detector_version": "9.9.9"}))
    with pytest.raises(CorridaInvalida, match="no es consistente"):
        cargar_corrida(tmp_path / "corrida")


def test_una_linea_que_no_es_un_evento_dice_el_numero_de_linea(fabrica: Fabrica) -> None:
    """Con 400 líneas, saber cuál se rompió es la diferencia entre arreglarlo y adivinar."""
    bueno = fabrica.cierre(10_200).model_dump_json()
    with pytest.raises(CorridaInvalida, match="línea 2"):
        cargar_eventos(f'{bueno}\n{{"no": "es un evento"}}\n')
    with pytest.raises(CorridaInvalida, match="línea 3"):
        cargar_eventos(f"{bueno}\n{bueno}\n{{tampoco es json\n")


def test_las_lineas_en_blanco_se_ignoran(fabrica: Fabrica) -> None:
    """Un archivo que termina en salto de línea es lo normal, no un error."""
    evento = fabrica.cierre(10_200)
    assert cargar_eventos(f"\n{evento.model_dump_json()}\n\n") == (evento,)


def test_un_tipo_de_evento_desconocido_detiene_la_carga(fabrica: Fabrica) -> None:
    """La ingesta lo conserva crudo; el arnés no puede medir con una parte del stream ciega.

    Si el arnés lo ignorara en silencio, la tasa de detección saldría calculada sobre un
    stream incompleto, que es peor que un error: se parece a un resultado.
    """
    crudo = json.loads(fabrica.cierre(10_200).model_dump_json())
    crudo["payload"]["kind"] = "driver_sneezed"
    with pytest.raises(CorridaInvalida, match="driver_sneezed"):
        cargar_eventos(json.dumps(crudo))


def test_un_etiquetado_solo_se_puede_leer_sin_los_eventos(tmp_path: Path) -> None:
    """Para medir acuerdo hacen falta dos anotaciones y ningún evento."""
    anotacion = _anotacion(etiquetadores=("ana",))
    archivo = tmp_path / "ana.json"
    archivo.write_text(anotacion.model_dump_json())
    assert cargar_anotacion(archivo) == anotacion


def test_un_etiquetado_que_no_existe_lo_dice(tmp_path: Path) -> None:
    with pytest.raises(CorridaInvalida):
        cargar_anotacion(tmp_path / "no-existe.json")


# ------------------------------------------------------------------------- el CLI


def test_el_cli_imprime_el_reporte_en_markdown(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["evaluar", str(SINTETICA)]) == 0
    salida = capsys.readouterr()
    assert salida.out == REPORTE_FIJADO.read_text(encoding="utf-8")
    assert "no es un resultado de detección" in salida.err


def test_el_cli_imprime_json_cuando_se_le_pide(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["evaluar", str(SINTETICA), "--json"]) == 0
    datos = json.loads(capsys.readouterr().out)
    assert datos["clip_id"] == "sintetica-01"


def test_el_cli_falla_con_codigo_1_si_no_puede_leer_la_corrida(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["evaluar", str(tmp_path)]) == 1
    assert "error:" in capsys.readouterr().err


def test_el_cli_devuelve_cero_aunque_las_metricas_salgan_mal(
    fabrica: Fabrica, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """El arnés reporta, no aprueba: qué tasa es aceptable no vive en un código de salida."""
    guardar_corrida(_corrida(), tmp_path / "corrida")
    assert main(["evaluar", str(tmp_path / "corrida")]) == 0
    assert "| Perdidos | 1 |" in capsys.readouterr().out


def test_el_cli_compara_dos_etiquetados(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    uno, otro = tmp_path / "ana.json", tmp_path / "beto.json"
    uno.write_text(_anotacion(etiquetadores=("ana",)).model_dump_json())
    otro.write_text(
        _anotacion(
            etiquetadores=("beto",),
            episodios=(
                Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=10_200, fin_ms=11_200),
            ),
        ).model_dump_json()
    )
    assert main(["acuerdo", str(uno), str(otro)]) == 0
    salida = capsys.readouterr().out
    assert "`ana` contra `beto`" in salida
    assert "| Episodios en común | 1 de 1 |" in salida


def test_el_cli_dice_por_que_no_puede_comparar_dos_clips_distintos(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    uno, otro = tmp_path / "ana.json", tmp_path / "beto.json"
    uno.write_text(_anotacion(etiquetadores=("ana",)).model_dump_json())
    otro.write_text(_anotacion(clip_id="otro-clip", etiquetadores=("beto",)).model_dump_json())
    assert main(["acuerdo", str(uno), str(otro)]) == 1
    assert "no mide a nadie" in capsys.readouterr().err


def test_el_cli_exige_una_orden(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit):
        main([])


def test_el_cli_se_puede_invocar_como_modulo() -> None:
    """`python -m swq_detector.harness` tiene que existir, no sólo la función `main`."""
    assert "swq_detector.harness.__main__" in sys.modules


# ------------------------------------------------------------------------- ayudantes


def _anotacion(**extra: object) -> Anotacion:
    base: dict[str, object] = {
        "clip_id": "nocturno-01",
        "fps": 30.0,
        "duracion_ms": 120_000,
        "conduccion_ms": 90_000,
        "episodios": (
            Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=10_000, fin_ms=11_000),
        ),
        "etiquetadores": ("ana", "beto"),
    }
    return Anotacion.model_validate(base | extra)


def _corrida(*eventos: object, **extra: object) -> Corrida:
    base: dict[str, object] = {
        "anotacion": _anotacion(),
        "eventos": eventos,
        "inicio_del_clip": INICIO,
        "procedencia": Procedencia.CLIP_REAL,
        "detector_version": DETECTOR,
        "thresholds_version": UMBRALES,
        "estado_inicial": MonitoringState.ACTIVE,
    }
    return Corrida.model_validate(base | extra)
