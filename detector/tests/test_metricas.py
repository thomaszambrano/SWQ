"""Las métricas, con los casos hostiles primero.

Lo que se prueba acá no es que las fórmulas sumen: es que las dos maneras conocidas de
hacer que un detector se vea mejor de lo que es queden cerradas. Un detector con histéresis
que emite seis eventos por episodio no puede subir su tasa de detección, y uno que
anticipa el inicio etiquetado no puede esconderlo en una latencia aplanada a cero.
"""

from datetime import timedelta

import pytest
from pydantic import ValidationError

from swq_contracts import (
    DrowsinessLevel,
    Event,
    Heartbeat,
    MonitoringState,
)
from swq_detector.harness import (
    Anotacion,
    Cobertura,
    Deteccion,
    Emparejamiento,
    Episodio,
    Latencias,
    TipoEpisodio,
    VentanaPerclos,
    comparar_perclos,
    detecciones,
    emparejar,
    latencias,
    perdidas_de_rostro,
    por_hora,
    reconstruir_cobertura,
    transiciones,
)

from conftest import INICIO, Fabrica

DURACION = 120_000


def _cierre(inicio: int, fin: int) -> Episodio:
    return Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=inicio, fin_ms=fin)


def _anotacion(*episodios: Episodio, **extra: object) -> Anotacion:
    base: dict[str, object] = {
        "clip_id": "nocturno-01",
        "fps": 30.0,
        "duracion_ms": DURACION,
        "episodios": episodios,
    }
    return Anotacion.model_validate(base | extra)


def _vistas(*eventos: Event) -> tuple[Deteccion, ...]:
    return detecciones(eventos, INICIO, DURACION)


def _cobertura(*eventos: Event, inicial: MonitoringState = MonitoringState.ACTIVE) -> Cobertura:
    return reconstruir_cobertura(transiciones(eventos, INICIO), inicial, DURACION)


# -------------------------------------------------------------------------- extracción


def test_solo_los_eventos_de_deteccion_entran_en_la_medicion(fabrica: Fabrica) -> None:
    """Un heartbeat no es una detección, y contarlo como falsa alarma sería absurdo."""
    eventos = (
        fabrica.cierre(10_000),
        fabrica.evento(
            Heartbeat(
                uptime_s=10,
                storage_free_mb=900,
                pending_events=0,
                monitoring_state=MonitoringState.ACTIVE,
            ),
            11_000,
        ),
        fabrica.cambio(12_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 12_000),
    )
    assert [v.kind for v in detecciones(eventos, INICIO, DURACION)] == ["prolonged_eye_closure"]


def test_un_evento_fuera_del_clip_no_produce_una_metrica_produce_un_error(
    fabrica: Fabrica,
) -> None:
    with pytest.raises(ValueError, match="no corresponde a este clip"):
        _vistas(fabrica.cierre(130_000))


def test_un_evento_anterior_al_inicio_del_clip_tambien_se_rechaza(fabrica: Fabrica) -> None:
    with pytest.raises(ValueError, match="fuera del clip"):
        _vistas(fabrica.cierre(5_000, occurred_at=INICIO - timedelta(seconds=3)))


def test_las_transiciones_salen_ordenadas_por_offset(fabrica: Fabrica) -> None:
    tarde = fabrica.cambio(40_000, MonitoringState.NO_FACE, MonitoringState.ACTIVE, 10_000)
    temprano = fabrica.cambio(30_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 30_000)
    assert [offset for offset, _ in transiciones((tarde, temprano), INICIO)] == [30_000, 40_000]


# ----------------------------------------------------------------------- emparejamiento


def test_un_episodio_con_su_evento_se_cuenta_una_vez_y_con_su_latencia(
    fabrica: Fabrica,
) -> None:
    resultado = emparejar(_anotacion(_cierre(10_000, 11_000)), _vistas(fabrica.cierre(10_200)))
    assert len(resultado.detectados) == 1
    assert resultado.detectados[0].latencia_ms == 200
    assert (resultado.perdidos, resultado.duplicados, resultado.falsos) == ((), (), ())


def test_un_evento_que_anticipa_el_inicio_etiquetado_da_latencia_negativa(
    fabrica: Fabrica,
) -> None:
    """Aplanar esto a cero esconde las dos explicaciones: anticipación y etiquetado corrido."""
    resultado = emparejar(_anotacion(_cierre(10_000, 11_000)), _vistas(fabrica.cierre(9_600)))
    assert resultado.detectados[0].latencia_ms == -400


def test_dos_eventos_en_un_mismo_episodio_son_un_acierto_y_un_duplicado(
    fabrica: Fabrica,
) -> None:
    """La histéresis no sube la tasa de detección. Es la trampa número uno."""
    vistas = _vistas(fabrica.cierre(10_200), fabrica.cierre(10_800))
    resultado = emparejar(_anotacion(_cierre(10_000, 11_000)), vistas)
    assert len(resultado.detectados) == 1
    assert len(resultado.duplicados) == 1
    assert resultado.falsos == ()
    assert latencias(resultado).tasa_de_deteccion == 1.0


def test_un_duplicado_no_se_cuenta_como_falsa_alarma(fabrica: Fabrica) -> None:
    """Y tampoco desaparece: el conductor escuchó seis pitos, y el reporte lo dice aparte."""
    vistas = _vistas(*[fabrica.cierre(10_100 + i * 100) for i in range(6)])
    resultado = emparejar(_anotacion(_cierre(10_000, 11_000)), vistas)
    assert (len(resultado.detectados), len(resultado.duplicados), resultado.falsos) == (1, 5, ())


def test_un_evento_fuera_de_tolerancia_es_falsa_alarma_y_el_episodio_una_perdida(
    fabrica: Fabrica,
) -> None:
    resultado = emparejar(_anotacion(_cierre(10_000, 11_000)), _vistas(fabrica.cierre(12_600)))
    assert resultado.detectados == ()
    assert resultado.perdidos == (_cierre(10_000, 11_000),)
    assert len(resultado.falsos) == 1


def test_el_borde_de_la_tolerancia_entra(fabrica: Fabrica) -> None:
    resultado = emparejar(_anotacion(_cierre(10_000, 11_000)), _vistas(fabrica.cierre(12_500)))
    assert len(resultado.detectados) == 1


def test_un_evento_del_tipo_equivocado_no_empareja(fabrica: Fabrica) -> None:
    """Acertar la hora no es acertar el hecho."""
    resultado = emparejar(_anotacion(_cierre(10_000, 11_000)), _vistas(fabrica.mirada(10_200)))
    assert resultado.detectados == ()
    assert len(resultado.perdidos) == 1
    assert len(resultado.falsos) == 1


def test_un_evento_no_puede_cubrir_dos_episodios(fabrica: Fabrica) -> None:
    """Cae en la tolerancia de los dos; se lo lleva el primero y el segundo es pérdida.

    Sin el uno a uno, un solo evento bien ubicado detectaría todos los episodios cercanos.
    """
    anotacion = _anotacion(_cierre(10_000, 11_000), _cierre(12_000, 13_000))
    resultado = emparejar(anotacion, _vistas(fabrica.cierre(11_500)))
    assert [d.episodio.inicio_ms for d in resultado.detectados] == [10_000]
    assert [p.inicio_ms for p in resultado.perdidos] == [12_000]
    assert (resultado.duplicados, resultado.falsos) == ((), ())


def test_dos_episodios_con_dos_eventos_se_reparten_en_orden(fabrica: Fabrica) -> None:
    anotacion = _anotacion(_cierre(10_000, 11_000), _cierre(20_000, 21_000))
    resultado = emparejar(anotacion, _vistas(fabrica.cierre(10_100), fabrica.cierre(20_300)))
    assert [(d.episodio.inicio_ms, d.latencia_ms) for d in resultado.detectados] == [
        (10_000, 100),
        (20_000, 300),
    ]


def test_un_clip_sin_episodios_solo_mide_falsas_alarmas(fabrica: Fabrica) -> None:
    resultado = emparejar(_anotacion(), _vistas(fabrica.cierre(10_000)))
    assert len(resultado.falsos) == 1
    assert latencias(resultado).tasa_de_deteccion is None


def test_cada_tipo_de_episodio_empareja_con_su_evento(fabrica: Fabrica) -> None:
    """El puente `KIND_ESPERADO` tiene que funcionar para los cuatro tipos, no para uno."""
    anotacion = _anotacion(
        _cierre(10_000, 11_000),
        Episodio(tipo=TipoEpisodio.PERCLOS_ALTO, inicio_ms=20_000, fin_ms=25_000),
        Episodio(
            tipo=TipoEpisodio.SOMNOLENCIA,
            inicio_ms=30_000,
            fin_ms=40_000,
            nivel=DrowsinessLevel.MODERATE,
        ),
        Episodio(tipo=TipoEpisodio.MIRADA_FUERA_DE_VIA, inicio_ms=50_000, fin_ms=52_000),
    )
    vistas = _vistas(
        fabrica.cierre(10_100),
        fabrica.perclos_alto(20_100),
        fabrica.somnolencia(30_100),
        fabrica.mirada(50_100),
    )
    resultado = emparejar(anotacion, vistas)
    assert len(resultado.detectados) == 4
    assert (resultado.perdidos, resultado.duplicados, resultado.falsos) == ((), (), ())


# ----------------------------------------------------------------------------- latencias


def test_los_percentiles_son_valores_que_algun_episodio_tuvo(fabrica: Fabrica) -> None:
    anotacion = _anotacion(*[_cierre(10_000 * i, 10_000 * i + 1_000) for i in range(1, 5)])
    vistas = _vistas(*[fabrica.cierre(10_000 * i + 100 * i) for i in range(1, 5)])
    resumen = latencias(emparejar(anotacion, vistas))
    assert (resumen.min_ms, resumen.p50_ms, resumen.p95_ms, resumen.max_ms) == (100, 200, 400, 400)
    assert resumen.tasa_de_deteccion == 1.0


def test_sin_detecciones_no_hay_percentiles_pero_si_tasa_cero() -> None:
    resumen = latencias(
        Emparejamiento(detectados=(), perdidos=(_cierre(1_000, 2_000),), duplicados=(), falsos=())
    )
    assert resumen.p50_ms is None
    assert resumen.tasa_de_deteccion == 0.0


def test_un_percentil_sin_detecciones_es_un_reporte_imposible() -> None:
    with pytest.raises(ValidationError, match="si y sólo si hubo algo que medir"):
        Latencias(detectados=0, perdidos=1, p50_ms=120)


# ------------------------------------------------------------------------------- perclos


def test_el_perclos_se_compara_ventana_por_ventana() -> None:
    referencia = (
        VentanaPerclos(inicio_ms=0, fin_ms=60_000, valor=0.20),
        VentanaPerclos(inicio_ms=60_000, fin_ms=120_000, valor=0.40),
    )
    detector = (
        VentanaPerclos(inicio_ms=0, fin_ms=60_000, valor=0.25),
        VentanaPerclos(inicio_ms=60_000, fin_ms=120_000, valor=0.30),
    )
    comparacion = comparar_perclos(referencia, detector)
    assert comparacion.ventanas == 2
    assert comparacion.mae == pytest.approx(0.075)
    assert comparacion.sesgo == pytest.approx(-0.025)
    assert comparacion.max_error == pytest.approx(0.10)


def test_comparar_rejillas_desalineadas_falla_en_vez_de_dar_un_numero_plausible() -> None:
    referencia = (VentanaPerclos(inicio_ms=0, fin_ms=60_000, valor=0.2),)
    detector = (VentanaPerclos(inicio_ms=10_000, fin_ms=70_000, valor=0.2),)
    with pytest.raises(ValueError, match="parece válido y no lo es"):
        comparar_perclos(referencia, detector)


def test_sin_perclos_de_referencia_no_hay_comparacion() -> None:
    with pytest.raises(ValueError, match="nada contra qué comparar"):
        comparar_perclos((), (VentanaPerclos(inicio_ms=0, fin_ms=60_000, valor=0.2),))


# ----------------------------------------------------------------------------- cobertura


def test_sin_transiciones_el_clip_entero_esta_en_el_estado_inicial() -> None:
    cobertura = reconstruir_cobertura((), MonitoringState.ACTIVE, DURACION)
    assert cobertura.ms_por_estado == {MonitoringState.ACTIVE: DURACION}
    assert cobertura.fraccion == 1.0


def test_la_cobertura_se_reconstruye_desde_las_transiciones(fabrica: Fabrica) -> None:
    cobertura = _cobertura(
        fabrica.cambio(30_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 30_000),
        fabrica.cambio(40_000, MonitoringState.NO_FACE, MonitoringState.ACTIVE, 10_000),
    )
    assert cobertura.ms_por_estado == {
        MonitoringState.ACTIVE: 110_000,
        MonitoringState.NO_FACE: 10_000,
    }
    assert cobertura.ms_confiables == 110_000


def test_el_tiempo_de_baja_confianza_no_cuenta_como_monitoreado(fabrica: Fabrica) -> None:
    """Es el estado donde el detector no sabe. Contarlo premia a la cámara sucia."""
    cobertura = _cobertura(
        fabrica.cambio(20_000, MonitoringState.ACTIVE, MonitoringState.LOW_CONFIDENCE, 20_000)
    )
    assert cobertura.ms_confiables == 20_000
    assert cobertura.fraccion == pytest.approx(1 / 6)


def test_la_cobertura_laxa_cuenta_lo_que_la_estricta_descarta_por_dudoso(
    fabrica: Fabrica,
) -> None:
    """Dudar no es lo mismo que no ver, y el reporte lleva las dos cifras.

    Las tasas se siguen dividiendo por el tiempo **estricto**: la laxa está para distinguir
    un clip difícil de un monitoreo que no estaba funcionando, no para mejorar un número.
    """
    cobertura = _cobertura(
        fabrica.cambio(20_000, MonitoringState.ACTIVE, MonitoringState.LOW_CONFIDENCE, 20_000)
    )
    assert cobertura.ms_confiables == 20_000
    assert cobertura.ms_laxos == DURACION
    assert cobertura.fraccion_laxa == pytest.approx(1.0)


def test_sin_rostro_no_entra_ni_en_la_cobertura_laxa(fabrica: Fabrica) -> None:
    """El límite de la laxitud: si no hay cara, no hay nada que medir con ningún criterio."""
    cobertura = _cobertura(
        fabrica.cambio(20_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 20_000)
    )
    assert cobertura.ms_laxos == 20_000
    assert cobertura.fraccion_laxa == pytest.approx(1 / 6)


def test_una_transicion_que_viene_de_otro_estado_delata_una_transicion_perdida(
    fabrica: Fabrica,
) -> None:
    with pytest.raises(ValueError, match="la cobertura es inventada"):
        _cobertura(fabrica.cambio(30_000, MonitoringState.NO_FACE, MonitoringState.ACTIVE, 5_000))


def test_una_duracion_declarada_que_no_cuadra_con_los_tiempos_delata_un_bug_del_equipo(
    fabrica: Fabrica,
) -> None:
    with pytest.raises(ValueError, match="se contradice consigo mismo"):
        _cobertura(
            fabrica.cambio(30_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 30_000),
            fabrica.cambio(40_000, MonitoringState.NO_FACE, MonitoringState.ACTIVE, 5_000),
        )


def test_la_primera_transicion_puede_declarar_cualquier_duracion_previa(
    fabrica: Fabrica,
) -> None:
    """Su estado previo empezó antes del clip, así que los offsets no la pueden verificar."""
    cobertura = _cobertura(
        fabrica.cambio(30_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 9_999_999)
    )
    assert cobertura.ms_confiables == 30_000


def test_una_transicion_fuera_del_clip_se_rechaza(fabrica: Fabrica) -> None:
    with pytest.raises(ValueError, match="fuera del clip"):
        _cobertura(
            fabrica.cambio(130_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 130_000)
        )


def test_una_cobertura_cuyos_estados_no_suman_el_clip_es_una_fraccion_inventada() -> None:
    with pytest.raises(ValidationError, match="falta o sobra tiempo"):
        Cobertura(duracion_ms=DURACION, ms_por_estado={MonitoringState.ACTIVE: 60_000})


def test_las_perdidas_de_rostro_cuentan_rostro_ausente_y_parcial(fabrica: Fabrica) -> None:
    eventos = (
        fabrica.cambio(10_000, MonitoringState.ACTIVE, MonitoringState.NO_FACE, 10_000),
        fabrica.cambio(20_000, MonitoringState.NO_FACE, MonitoringState.ACTIVE, 10_000),
        fabrica.cambio(30_000, MonitoringState.ACTIVE, MonitoringState.FACE_PARTIAL, 10_000),
        fabrica.cambio(40_000, MonitoringState.FACE_PARTIAL, MonitoringState.ACTIVE, 10_000),
        fabrica.cambio(50_000, MonitoringState.ACTIVE, MonitoringState.LOW_LIGHT, 10_000),
    )
    assert perdidas_de_rostro(transiciones(eventos, INICIO)) == 2


# --------------------------------------------------------------------------------- tasas


def test_una_tasa_por_hora_se_calcula_sobre_el_tiempo_que_se_le_pasa() -> None:
    assert por_hora(3, 3_600_000) == 3.0
    assert por_hora(1, 1_800_000) == 2.0


def test_sin_tiempo_medible_la_tasa_es_desconocida_no_cero() -> None:
    """Devolver 0,0 acá es cómo una corrida sin cobertura muestra cero falsas alarmas."""
    assert por_hora(0, 0) is None
    assert por_hora(5, 0) is None
