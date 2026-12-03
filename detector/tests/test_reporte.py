"""El reporte: las dos reglas que el proyecto no quiere dejar en un README.

`Tasa` no existe sin su cobertura (ADR 016) y un número de simulador no se puede citar como
resultado de detección (ADR 012). Las dos son tipos, y acá se prueba que lo sean de verdad.
"""

import pytest
from pydantic import ValidationError

from swq_contracts import DrowsinessLevel, Event, MonitoringState
from swq_detector.harness import (
    TOLERANCIA_MS,
    Anotacion,
    Corrida,
    Denominador,
    Episodio,
    Procedencia,
    Reporte,
    Tasa,
    TipoEpisodio,
    VentanaPerclos,
    evaluar,
)

from conftest import DETECTOR, INICIO, UMBRALES, Fabrica

DURACION = 120_000
VENTANAS = (
    VentanaPerclos(inicio_ms=0, fin_ms=60_000, valor=0.10),
    VentanaPerclos(inicio_ms=60_000, fin_ms=120_000, valor=0.30),
)
EPISODIOS = (
    Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=10_000, fin_ms=11_000),
    Episodio(
        tipo=TipoEpisodio.SOMNOLENCIA,
        inicio_ms=60_000,
        fin_ms=70_000,
        nivel=DrowsinessLevel.MODERATE,
    ),
)


def _anotacion(**extra: object) -> Anotacion:
    base: dict[str, object] = {
        "clip_id": "nocturno-01",
        "fps": 30.0,
        "duracion_ms": DURACION,
        "conduccion_ms": 90_000,
        "episodios": EPISODIOS,
        "perclos": VENTANAS,
        "etiquetadores": ("ana", "beto"),
    }
    return Anotacion.model_validate(base | extra)


def _corrida(*eventos: Event, **extra: object) -> Corrida:
    base: dict[str, object] = {
        "anotacion": _anotacion(),
        "eventos": eventos,
        "inicio_del_clip": INICIO,
        "procedencia": Procedencia.CLIP_REAL,
        "detector_version": DETECTOR,
        "thresholds_version": UMBRALES,
        "perclos_detector": VENTANAS,
        # Explícita, y distinta de la de por omisión: una corrida con la tolerancia del ADR 019
        # sin medir avisa, y acá lo que se prueba es un reporte sin avisos.
        "tolerancia_ms": 1_200,
    }
    return Corrida.model_validate(base | extra)


def _corrida_completa(fabrica: Fabrica, **extra: object) -> Corrida:
    """Un clip con dos episodios detectados, una falsa alarma y una pérdida de rostro."""
    return _corrida(
        fabrica.cierre(10_200),
        fabrica.cambio(30_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 30_000),
        fabrica.cambio(40_000, MonitoringState.NO_FACE, MonitoringState.ACTIVE, 10_000),
        fabrica.somnolencia(60_500),
        fabrica.mirada(80_000),
        **extra,
    )


# ---------------------------------------------------------------------- de punta a punta


def test_una_corrida_completa_da_el_reporte_esperado(fabrica: Fabrica) -> None:
    reporte = evaluar(_corrida_completa(fabrica))

    assert reporte.clip_id == "nocturno-01"
    assert reporte.denominador is Denominador.CONDUCCION_ANOTADA
    assert reporte.ms_denominador == 90_000
    assert reporte.cobertura.ms_confiables == 110_000
    assert (reporte.latencia.detectados, reporte.latencia.perdidos) == (2, 0)
    assert (reporte.latencia.min_ms, reporte.latencia.max_ms) == (200, 500)
    assert reporte.duplicados == 0
    assert reporte.falsas_alarmas.cantidad == 1
    assert reporte.rostro_perdido.cantidad == 1
    assert reporte.perclos is not None
    assert reporte.perclos.ventanas == 2
    assert reporte.avisos == ()


def test_la_tasa_sobre_conduccion_y_la_tasa_sobre_tiempo_monitoreado_son_distintas(
    fabrica: Fabrica,
) -> None:
    """Son 90 s de conducción anotada y 110 s de monitoreo confiable: no es el mismo número."""
    tasa = evaluar(_corrida_completa(fabrica)).falsas_alarmas
    assert tasa.por_hora == pytest.approx(40.0)
    assert tasa.por_hora_monitoreada == pytest.approx(32.727, abs=0.001)


def test_el_markdown_lleva_las_dos_tasas_y_la_cobertura(fabrica: Fabrica) -> None:
    markdown = evaluar(_corrida_completa(fabrica)).a_markdown()
    assert "# Corrida — `nocturno-01`" in markdown
    assert "40,00/h" in markdown
    assert "32,73/h monitoreada" in markdown
    assert "91,7%" in markdown
    assert "±1200 ms" in markdown
    assert "Ninguno." in markdown
    assert "ADR 012" not in markdown


def test_el_reporte_viaja_en_json_sin_perder_nada(fabrica: Fabrica) -> None:
    reporte = evaluar(_corrida_completa(fabrica))
    assert Reporte.model_validate_json(reporte.a_json()) == reporte


# ----------------------------------------------------------------- ADR 012: la procedencia


@pytest.mark.parametrize(
    "procedencia", [Procedencia.SIMULADOR, Procedencia.SINTETICO, Procedencia.CLIP_REAL]
)
def test_solo_un_clip_real_cuenta_como_resultado_de_deteccion(
    fabrica: Fabrica, procedencia: Procedencia
) -> None:
    reporte = evaluar(_corrida_completa(fabrica, procedencia=procedencia))
    assert reporte.cuenta_como_resultado_de_deteccion is (procedencia is Procedencia.CLIP_REAL)


def test_un_reporte_de_simulador_abre_diciendo_que_no_es_un_resultado(fabrica: Fabrica) -> None:
    """Para que nadie lo cite seis meses después sin saber de dónde salió."""
    markdown = evaluar(_corrida_completa(fabrica, procedencia=Procedencia.SIMULADOR)).a_markdown()
    encabezado = markdown.split("\n\n")[1]
    assert "no cuenta como resultado de detección" in encabezado
    assert "ADR 012" in encabezado
    assert "`simulador`" in encabezado


# ------------------------------------------------------------------- ADR 016: la cobertura


def test_una_tasa_no_se_puede_construir_sin_su_tiempo_monitoreado() -> None:
    """El ADR 016 como tipo: no hay forma de armar una tasa pelada."""
    with pytest.raises(ValidationError):
        Tasa(cantidad=3, ms_denominador=3_600_000)  # type: ignore[call-arg]


def test_una_tasa_sin_tiempo_monitoreado_lo_dice_en_vez_de_mostrar_cero() -> None:
    tasa = Tasa(cantidad=0, ms_denominador=3_600_000, ms_monitoreados=0)
    assert tasa.por_hora_monitoreada is None
    assert "sin tiempo monitoreado" in str(tasa)


# -------------------------------------------------------------------------------- avisos


def test_un_clip_lento_avisa_que_no_sirve_para_la_velocidad_de_apertura(
    fabrica: Fabrica,
) -> None:
    corrida = _corrida_completa(fabrica, anotacion=_anotacion(fps=15.0))
    assert any("15,0 fps" in aviso for aviso in evaluar(corrida).avisos)


def test_un_perclos_de_referencia_sin_comparacion_avisa_que_no_se_comparo(
    fabrica: Fabrica,
) -> None:
    """Que no se haya comparado no es que haya salido bien."""
    reporte = evaluar(_corrida_completa(fabrica, perclos_detector=()))
    assert reporte.perclos is None
    assert any("la comparación no se hizo" in aviso for aviso in reporte.avisos)


def test_un_clip_sin_episodios_avisa_que_no_mide_tasa_de_deteccion(fabrica: Fabrica) -> None:
    reporte = evaluar(_corrida_completa(fabrica, anotacion=_anotacion(episodios=())))
    assert reporte.latencia.tasa_de_deteccion is None
    assert any("no tiene episodios etiquetados" in aviso for aviso in reporte.avisos)


def test_poca_cobertura_avisa_que_las_tasas_significan_menos(fabrica: Fabrica) -> None:
    corrida = _corrida(
        fabrica.cambio(10_000, MonitoringState.ACTIVE, MonitoringState.CAMERA_BLOCKED, 10_000),
        fabrica.cambio(110_000, MonitoringState.CAMERA_BLOCKED, MonitoringState.ACTIVE, 100_000),
    )
    reporte = evaluar(corrida)
    assert reporte.cobertura.ms_confiables == 20_000
    assert any("cobertura de 16,7%" in aviso for aviso in reporte.avisos)


def test_los_duplicados_se_nombran_como_histeresis_y_no_como_falsas_alarmas(
    fabrica: Fabrica,
) -> None:
    reporte = evaluar(_corrida(fabrica.cierre(10_200), fabrica.cierre(10_700)))
    assert (reporte.duplicados, reporte.falsas_alarmas.cantidad) == (1, 0)
    assert any("histéresis" in aviso for aviso in reporte.avisos)


def test_un_solo_etiquetador_avisa_que_la_referencia_es_una_opinion(fabrica: Fabrica) -> None:
    corrida = _corrida_completa(fabrica, anotacion=_anotacion(etiquetadores=("ana",)))
    assert any("etiquetador(es)" in aviso for aviso in evaluar(corrida).avisos)


def test_la_tolerancia_por_omision_avisa_que_no_esta_medida(fabrica: Fabrica) -> None:
    """La decisión abierta del ADR 019 viaja en el reporte, no en el ADR solamente.

    Mientras la tolerancia sea la de por omisión, la tasa de detección depende de una
    constante elegida a ojo, y quien lea el reporte tiene que saberlo sin ir al ADR.
    """
    reporte = evaluar(_corrida_completa(fabrica, tolerancia_ms=TOLERANCIA_MS))
    assert any("no está medida" in aviso for aviso in reporte.avisos)
    assert any("ADR 019" in aviso for aviso in reporte.avisos)


def test_una_tolerancia_elegida_a_proposito_no_avisa(fabrica: Fabrica) -> None:
    reporte = evaluar(_corrida_completa(fabrica, tolerancia_ms=TOLERANCIA_MS + 1))
    assert not any("ADR 019" in aviso for aviso in reporte.avisos)


def test_sin_tiempo_de_conduccion_avisa_que_el_denominador_es_el_clip_completo(
    fabrica: Fabrica,
) -> None:
    """Sin `conduccion_ms` las tasas incluyen el tiempo detenido y salen más bajas."""
    corrida = _corrida_completa(fabrica, anotacion=_anotacion(conduccion_ms=None))
    reporte = evaluar(corrida)
    assert reporte.denominador is Denominador.CLIP_COMPLETO
    assert any("el denominador es el clip completo" in aviso for aviso in reporte.avisos)


def test_con_tiempo_de_conduccion_no_avisa_del_denominador(fabrica: Fabrica) -> None:
    reporte = evaluar(_corrida_completa(fabrica))
    assert not any("denominador es el clip completo" in aviso for aviso in reporte.avisos)


# ------------------------------------------------- las dos coberturas, estricta y laxa


def test_un_clip_oscuro_se_distingue_de_una_camara_tapada(fabrica: Fabrica) -> None:
    """La misma cobertura estricta, dos problemas distintos, y el reporte lo dice.

    Con poca luz el detector sigue viendo y desconfía; con la lente tapada no ve nada. Si
    sólo se reporta la cobertura estricta, los dos clips salen con el mismo 16,7% y nadie
    sabe si hay que mejorar el detector o limpiar el vidrio.
    """
    oscuro = evaluar(
        _corrida(
            fabrica.cambio(10_000, MonitoringState.ACTIVE, MonitoringState.LOW_LIGHT, 10_000),
            fabrica.cambio(110_000, MonitoringState.LOW_LIGHT, MonitoringState.ACTIVE, 100_000),
        )
    )
    tapada = evaluar(
        _corrida(
            fabrica.cambio(10_000, MonitoringState.ACTIVE, MonitoringState.CAMERA_BLOCKED, 10_000),
            fabrica.cambio(
                110_000, MonitoringState.CAMERA_BLOCKED, MonitoringState.ACTIVE, 100_000
            ),
        )
    )

    assert oscuro.cobertura.ms_confiables == tapada.cobertura.ms_confiables == 20_000
    assert oscuro.cobertura.fraccion_laxa == pytest.approx(1.0)
    assert tapada.cobertura.fraccion_laxa == pytest.approx(1 / 6)
    assert any("clip difícil y no una cámara tapada" in aviso for aviso in oscuro.avisos)
    assert not any("cámara tapada" in aviso for aviso in tapada.avisos)


def test_el_markdown_lleva_las_dos_coberturas(fabrica: Fabrica) -> None:
    markdown = evaluar(_corrida_completa(fabrica)).a_markdown()
    assert "| Cobertura | 91,7%" in markdown
    assert "| Cobertura laxa | 91,7%" in markdown
