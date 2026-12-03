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
    INICIO_POR_OMISION,
    MANIFIESTO,
    Anotacion,
    Corrida,
    CorridaInvalida,
    Episodio,
    Fidelidad,
    Procedencia,
    TipoEpisodio,
    barrido,
    cargar_anotacion,
    cargar_corrida,
    cargar_eventos,
    evaluar,
    guardar_corrida,
    reproducir,
)
from swq_detector.harness.__main__ import main

from conftest import DETECTOR, INICIO, UMBRALES, Fabrica

CORRIDAS = Path(__file__).parent / "corridas"
SINTETICA = CORRIDAS / "sintetica-01"
REPORTE_FIJADO = CORRIDAS / "sintetica-01.reporte.md"
SIMULADA = CORRIDAS / "simulada-01"
REPORTE_SIMULADO = CORRIDAS / "simulada-01.reporte.md"

LIBRETO_DE_LA_SIMULADA = Fidelidad(
    latencia_ms=400,
    pierde=(3,),
    duplica=(1,),
    falsas_alarmas_ms=(305_000, 455_000),
    ciego=((120_000, 180_000),),
    error_perclos=0.02,
)
"""El libreto con el que se generó `simulada-01`. Es la respuesta conocida del reporte.

Se regenera con el mismo CLI que la produjo, leyendo su propia anotación:

    python -m swq_detector.harness reproducir \\
        detector/tests/corridas/simulada-01/anotacion.json detector/tests/corridas/simulada-01 \\
        --latencia-ms 400 --pierde 3 --duplica 1 \\
        --falsa-alarma-ms 305000 455000 --ciego 120000:180000 --error-perclos 0.02
    python -m swq_detector.harness evaluar detector/tests/corridas/simulada-01 \\
        > detector/tests/corridas/simulada-01.reporte.md
"""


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


# --------------------------------------------- la corrida fija que salió del equipo falso


def test_la_corrida_simulada_se_puede_leer_del_repositorio() -> None:
    corrida = cargar_corrida(SIMULADA)
    assert corrida.anotacion.clip_id == "simulada-01"
    assert len(corrida.anotacion.episodios) == 8
    assert corrida.procedencia is Procedencia.SIMULADOR


def test_la_corrida_simulada_da_el_reporte_fijado() -> None:
    """Lo mismo que la sintética, pero sobre un stream que pasó por outbox y servidor."""
    reporte = evaluar(cargar_corrida(SIMULADA))
    assert reporte.a_markdown() == REPORTE_SIMULADO.read_text(encoding="utf-8")


def test_el_reporte_fijado_dice_exactamente_lo_que_el_libreto_prometio() -> None:
    """El archivo del repositorio contra la fidelidad, no contra otra corrida del arnés.

    Esto es lo que no se podía probar antes de tener el equipo falso: que 87,5% sea la cifra
    correcta y no sólo la cifra estable. Siete de ocho, porque el libreto perdió uno.
    """
    reporte = evaluar(cargar_corrida(SIMULADA))
    episodios = len(reporte_episodios := cargar_corrida(SIMULADA).anotacion.episodios)

    assert reporte.latencia.perdidos == len(LIBRETO_DE_LA_SIMULADA.pierde)
    assert reporte.latencia.detectados == episodios - len(LIBRETO_DE_LA_SIMULADA.pierde)
    assert reporte.latencia.tasa_de_deteccion == pytest.approx(7 / 8)
    assert reporte.duplicados == len(LIBRETO_DE_LA_SIMULADA.duplica)
    assert reporte.falsas_alarmas.cantidad == len(LIBRETO_DE_LA_SIMULADA.falsas_alarmas_ms)
    assert reporte.latencia.p50_ms == LIBRETO_DE_LA_SIMULADA.latencia_ms
    assert reporte.cobertura.fraccion == pytest.approx(0.9)
    assert reporte.perclos is not None
    assert reporte.perclos.mae == pytest.approx(LIBRETO_DE_LA_SIMULADA.error_perclos)
    assert reporte_episodios[3].tipo is TipoEpisodio.PERCLOS_ALTO


def test_volver_a_tocar_el_libreto_da_el_mismo_reporte() -> None:
    """Si el libreto se vuelve a tocar hoy, sale el mismo Markdown que está en el repositorio.

    Los `event_id` cambian —son UUIDv7 con azar— y el reporte no, porque ninguna métrica
    depende de un identificador. Esta prueba es la que avisa si el equipo simulado cambia de
    comportamiento sin que nadie regenere la corrida fija.
    """
    corrida = reproducir(
        cargar_corrida(SIMULADA).anotacion,
        fidelidad=LIBRETO_DE_LA_SIMULADA,
        inicio_del_clip=INICIO_POR_OMISION,
    )
    assert evaluar(corrida).a_markdown() == REPORTE_SIMULADO.read_text(encoding="utf-8")


def test_el_875_de_la_corrida_fija_no_lo_decide_la_tolerancia() -> None:
    """La cifra del reporte fijado sobrevive a mover la constante del ADR 019 veinte veces.

    Los episodios de la corrida duran más que los 400 ms de latencia del libreto, así que el
    evento cae adentro del tramo etiquetado con tolerancia o sin ella. Mientras esto pase, el
    87,5% que publica el reporte es del libreto y no de la constante elegida a ojo.
    """
    sensibilidad = barrido(cargar_corrida(SIMULADA))

    assert sensibilidad.recorrido == 0.0
    assert not sensibilidad.la_constante_decide_la_cifra
    assert {punto.detectados for punto in sensibilidad.puntos} == {7}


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


def test_el_cli_barre_las_tolerancias_de_una_corrida(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sensibilidad", str(SIMULADA)]) == 0
    salida = capsys.readouterr().out
    assert "Sensibilidad a la tolerancia — `simulada-01`" in salida
    assert "| ±1500 ms ← |" in salida
    assert "no decide la cifra" in salida


def test_el_cli_acepta_las_tolerancias_del_barrido(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sensibilidad", str(SIMULADA), "--tolerancia-ms", "100", "9000"]) == 0
    salida = capsys.readouterr().out
    assert "| ±100 ms |" in salida and "| ±9000 ms |" in salida
    assert "±1500" not in salida


def test_el_cli_no_barre_con_una_sola_tolerancia(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["sensibilidad", str(SIMULADA), "--tolerancia-ms", "1500"]) == 1
    assert "al menos dos tolerancias distintas" in capsys.readouterr().err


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
