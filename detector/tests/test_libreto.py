"""El lazo completo: una anotación entra, un equipo simulado la toca, y el reporte cuadra.

Cada prueba de acá tiene la misma forma: se declara una `Fidelidad`, y lo que el reporte
diga tiene que ser exactamente lo que la fidelidad prometió. No hay aproximaciones ni
promedios. Si el arnés cuenta mal uno de ocho episodios, alguna de estas falla con el número
equivocado a la vista, y eso es lo único que puede verificar un arnés que mide lo que él
mismo produce.
"""

from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from swq_contracts import DrowsinessLevel, MonitoringState
from swq_detector.harness import (
    PAYLOAD_POR_TIPO,
    Anotacion,
    Corrida,
    Episodio,
    Fidelidad,
    LibretoInvalido,
    Procedencia,
    TipoEpisodio,
    VentanaPerclos,
    cargar_corrida,
    corrida_de,
    evaluar,
    guardar_corrida,
    perclos_del_detector,
    reproducir,
    tocar,
)
from swq_simulator import Equipo, Outbox, ServidorEnMemoria, reloj_de

DURACION_MS = 600_000
CONDUCCION_MS = 540_000
INICIO = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)

EPISODIOS = (
    Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=10_000, fin_ms=12_500),
    Episodio(tipo=TipoEpisodio.MIRADA_FUERA_DE_VIA, inicio_ms=40_000, fin_ms=43_000),
    Episodio(
        tipo=TipoEpisodio.SOMNOLENCIA,
        inicio_ms=95_000,
        fin_ms=125_000,
        nivel=DrowsinessLevel.MODERATE,
    ),
    Episodio(tipo=TipoEpisodio.PERCLOS_ALTO, inicio_ms=200_000, fin_ms=260_000),
)

PERCLOS = (
    VentanaPerclos(inicio_ms=0, fin_ms=60_000, valor=0.08),
    VentanaPerclos(inicio_ms=60_000, fin_ms=120_000, valor=0.22),
    VentanaPerclos(inicio_ms=120_000, fin_ms=180_000, valor=0.31),
)


@pytest.fixture
def anotacion() -> Anotacion:
    return Anotacion(
        clip_id="libreto-01",
        fps=30.0,
        duracion_ms=DURACION_MS,
        conduccion_ms=CONDUCCION_MS,
        episodios=EPISODIOS,
        perclos=PERCLOS,
    )


# ------------------------------------------------------------------- lo que promete sale


def test_la_fidelidad_perfecta_detecta_todo(anotacion: Anotacion) -> None:
    reporte = evaluar(reproducir(anotacion, inicio_del_clip=INICIO))

    assert reporte.latencia.detectados == len(EPISODIOS)
    assert reporte.latencia.perdidos == 0
    assert reporte.latencia.tasa_de_deteccion == 1.0
    assert reporte.duplicados == 0
    assert reporte.falsas_alarmas.cantidad == 0


def test_la_latencia_declarada_es_la_que_mide_el_arnes(anotacion: Anotacion) -> None:
    reporte = evaluar(
        reproducir(anotacion, fidelidad=Fidelidad(latencia_ms=400), inicio_del_clip=INICIO)
    )

    assert reporte.latencia.min_ms == 400
    assert reporte.latencia.p50_ms == 400
    assert reporte.latencia.max_ms == 400


def test_un_detector_que_anticipa_da_latencia_negativa(anotacion: Anotacion) -> None:
    """El ADR 019 pide latencia con signo. Un evento antes del episodio no es una pérdida."""
    reporte = evaluar(
        reproducir(anotacion, fidelidad=Fidelidad(latencia_ms=-500), inicio_del_clip=INICIO)
    )

    assert reporte.latencia.detectados == len(EPISODIOS)
    assert reporte.latencia.p50_ms == -500


def test_pierde_aparece_como_perdido(anotacion: Anotacion) -> None:
    reporte = evaluar(
        reproducir(anotacion, fidelidad=Fidelidad(pierde=(1, 3)), inicio_del_clip=INICIO)
    )

    assert reporte.latencia.perdidos == 2
    assert reporte.latencia.detectados == 2
    assert reporte.latencia.tasa_de_deteccion == 0.5
    # Lo que no se emitió no puede aparecer como falsa alarma en ningún lado.
    assert reporte.falsas_alarmas.cantidad == 0


def test_duplica_es_duplicado_y_no_falsa_alarma(anotacion: Anotacion) -> None:
    """Dos eventos dentro del mismo episodio son histéresis, y el ADR 019 los separa."""
    reporte = evaluar(
        reproducir(anotacion, fidelidad=Fidelidad(duplica=(0,)), inicio_del_clip=INICIO)
    )

    assert reporte.duplicados == 1
    assert reporte.falsas_alarmas.cantidad == 0
    assert reporte.latencia.detectados == len(EPISODIOS)


def test_la_falsa_alarma_se_cuenta_sobre_el_tiempo_de_conduccion(anotacion: Anotacion) -> None:
    fidelidad = Fidelidad(falsas_alarmas_ms=(300_000, 400_000))
    reporte = evaluar(reproducir(anotacion, fidelidad=fidelidad, inicio_del_clip=INICIO))

    assert reporte.falsas_alarmas.cantidad == 2
    assert reporte.falsas_alarmas.ms_denominador == CONDUCCION_MS
    assert reporte.falsas_alarmas.por_hora == pytest.approx(2 * 3_600_000 / CONDUCCION_MS)
    # Y sigue detectando todo: una falsa alarma no se come un episodio.
    assert reporte.latencia.detectados == len(EPISODIOS)


def test_el_tramo_ciego_baja_la_cobertura_exactamente(anotacion: Anotacion) -> None:
    """Sesenta segundos tapados de seiscientos son 90% de cobertura, no "casi todo"."""
    fidelidad = Fidelidad(ciego=((120_000, 180_000),))
    reporte = evaluar(reproducir(anotacion, fidelidad=fidelidad, inicio_del_clip=INICIO))

    assert reporte.cobertura.fraccion == pytest.approx(0.9)
    assert reporte.cobertura.ms_confiables == DURACION_MS - 60_000
    assert reporte.cobertura.ms_por_estado[MonitoringState.CAMERA_BLOCKED] == 60_000
    assert reporte.falsas_alarmas.ms_monitoreados == DURACION_MS - 60_000


def test_el_tramo_ciego_laxo_cuenta_como_viendo(anotacion: Anotacion) -> None:
    """`low_light` ve mal pero ve: estricta baja, laxa no (ADR 016)."""
    fidelidad = Fidelidad(ciego=((120_000, 180_000),), estado_ciego=MonitoringState.LOW_LIGHT)
    reporte = evaluar(reproducir(anotacion, fidelidad=fidelidad, inicio_del_clip=INICIO))

    assert reporte.cobertura.fraccion == pytest.approx(0.9)
    assert reporte.cobertura.fraccion_laxa == pytest.approx(1.0)


def test_los_latidos_no_son_falsas_alarmas(anotacion: Anotacion) -> None:
    """Nueve latidos en diez minutos, y ninguno aparece en una tasa de detección."""
    corrida = reproducir(anotacion, inicio_del_clip=INICIO)

    latidos = [e for e in corrida.eventos if e.payload.kind == "heartbeat"]
    assert len(latidos) == DURACION_MS // 60_000 - 1
    assert evaluar(corrida).falsas_alarmas.cantidad == 0


def test_el_error_de_perclos_es_el_mae_del_reporte(anotacion: Anotacion) -> None:
    reporte = evaluar(
        reproducir(anotacion, fidelidad=Fidelidad(error_perclos=0.02), inicio_del_clip=INICIO)
    )

    assert reporte.perclos is not None
    assert reporte.perclos.ventanas == len(PERCLOS)
    assert reporte.perclos.mae == pytest.approx(0.02)
    assert reporte.perclos.sesgo == pytest.approx(0.02)


def test_sin_perclos_no_hay_comparacion_y_el_reporte_lo_dice(anotacion: Anotacion) -> None:
    reporte = evaluar(
        reproducir(anotacion, fidelidad=Fidelidad(reporta_perclos=False), inicio_del_clip=INICIO)
    )

    assert reporte.perclos is None
    assert any("perclos" in aviso.lower() for aviso in reporte.avisos)


def test_el_perclos_del_detector_usa_la_rejilla_de_la_referencia(anotacion: Anotacion) -> None:
    """Si la rejilla no coincide, `comparar_perclos` se niega — y tiene razón."""
    ventanas = perclos_del_detector(anotacion, Fidelidad(error_perclos=-0.05))

    assert [(v.inicio_ms, v.fin_ms) for v in ventanas] == [(v.inicio_ms, v.fin_ms) for v in PERCLOS]
    # El valor se recorta a [0, 1]: 0,08 - 0,05 sigue siendo legal, pero nada baja de cero.
    assert ventanas[0].valor == pytest.approx(0.03)


# ----------------------------------------------------------------- de dónde viene el dato


def test_la_corrida_sale_marcada_como_simulador(anotacion: Anotacion) -> None:
    """ADR 012: ningún número de acá cuenta como resultado de detección."""
    reporte = evaluar(reproducir(anotacion, inicio_del_clip=INICIO))

    assert reporte.procedencia is Procedencia.SIMULADOR
    assert not reporte.cuenta_como_resultado_de_deteccion
    assert "no cuenta como resultado de detección" in reporte.a_markdown()


def test_lo_que_se_mide_es_lo_que_llego_al_servidor(anotacion: Anotacion) -> None:
    """Con la red limpia, el stream entregado es contiguo y empieza en el turno."""
    corrida = reproducir(anotacion, inicio_del_clip=INICIO)

    assert [e.seq for e in corrida.eventos] == list(range(len(corrida.eventos)))
    assert corrida.eventos[0].payload.kind == "shift_start"
    assert corrida.eventos[-1].payload.kind == "shift_end"


def test_un_descarte_del_outbox_deja_hueco_y_el_arnes_se_niega(anotacion: Anotacion) -> None:
    """ADR 020 contra ADR 019: un descarte declarado no se puede medir como si no pasara.

    El outbox chico sin red tira latidos —la clase descartable— y la secuencia queda con
    huecos. El arnés no los rellena ni los ignora: se niega, porque un hueco en un archivo
    que debería estar completo es pérdida y no hay red a quién culpar.
    """
    servidor = ServidorEnMemoria()
    equipo = Equipo(servidor, reloj=reloj_de(INICIO), outbox=Outbox(capacidad=6))
    tocar(anotacion, equipo)
    equipo.drenar()

    assert equipo.outbox.total_descartado > 0
    assert servidor.descartes_declarados(), "el descarte tiene que venir declarado"

    with pytest.raises(ValidationError, match="faltan los seq"):
        corrida_de(
            anotacion,
            servidor.eventos,
            inicio_del_clip=INICIO,
            detector_version=equipo.detector_version,
            thresholds_version=equipo.thresholds_version,
        )


def test_tocar_no_entrega_nada_por_su_cuenta(anotacion: Anotacion) -> None:
    """El clip grabado sin señal: el equipo vivió el turno y el servidor no vio nada."""
    servidor = ServidorEnMemoria()
    equipo = Equipo(servidor, reloj=reloj_de(INICIO))
    tocar(anotacion, equipo)

    assert len(servidor) == 0
    assert len(equipo.outbox) > 0


# -------------------------------------------------------- los libretos que no se aceptan


def test_una_falsa_alarma_dentro_de_un_episodio_se_rechaza(anotacion: Anotacion) -> None:
    """El arnés la contaría como duplicado, así que el libreto prometería algo imposible."""
    with pytest.raises(LibretoInvalido, match="duplicado"):
        reproducir(anotacion, fidelidad=Fidelidad(falsas_alarmas_ms=(11_000,)))


def test_una_falsa_alarma_fuera_del_clip_se_rechaza(anotacion: Anotacion) -> None:
    with pytest.raises(LibretoInvalido, match="fuera del clip"):
        reproducir(anotacion, fidelidad=Fidelidad(falsas_alarmas_ms=(DURACION_MS + 1,)))


def test_un_indice_que_no_existe_se_rechaza(anotacion: Anotacion) -> None:
    with pytest.raises(LibretoInvalido, match="episodios \\[9\\]"):
        reproducir(anotacion, fidelidad=Fidelidad(pierde=(9,)))


def test_un_tramo_ciego_mas_largo_que_el_clip_se_rechaza(anotacion: Anotacion) -> None:
    with pytest.raises(LibretoInvalido, match="tramo ciego"):
        reproducir(anotacion, fidelidad=Fidelidad(ciego=((0, DURACION_MS + 1),)))


def test_una_latencia_que_saca_el_evento_del_clip_se_rechaza(anotacion: Anotacion) -> None:
    with pytest.raises(LibretoInvalido, match="fuera del clip"):
        reproducir(anotacion, fidelidad=Fidelidad(latencia_ms=-20_000))


def test_un_episodio_no_puede_perderse_y_duplicarse(anotacion: Anotacion) -> None:
    with pytest.raises(ValidationError, match="no puede además detectarse dos veces"):
        Fidelidad(pierde=(2,), duplica=(2,))


def test_los_indices_no_se_repiten() -> None:
    with pytest.raises(ValidationError, match="repite un índice"):
        Fidelidad(pierde=(1, 1))


def test_los_tramos_ciegos_no_se_solapan() -> None:
    with pytest.raises(ValidationError, match="se solapan"):
        Fidelidad(ciego=((0, 10_000), (5_000, 20_000)))


def test_un_tramo_ciego_tiene_que_durar() -> None:
    with pytest.raises(ValidationError, match="no dura nada"):
        Fidelidad(ciego=((10_000, 10_000),))


def test_un_equipo_ya_encendido_no_toca_el_clip(anotacion: Anotacion) -> None:
    """Los offsets del arnés describen el clip desde t=0, o no describen nada."""
    equipo = Equipo(ServidorEnMemoria(), reloj=reloj_de(INICIO))
    equipo.avanzar(5_000)

    with pytest.raises(LibretoInvalido, match="ya lleva 5000 ms encendido"):
        tocar(anotacion, equipo)


def test_la_somnolencia_sin_nivel_no_se_inventa() -> None:
    """`Episodio` ya lo prohíbe; la guarda está por si alguien salta la validación.

    Se construye con `model_construct` justo por eso: el día que el episodio deje de exigir
    el nivel, el libreto sigue negándose a inventarlo en vez de emitir un `alert` cualquiera.
    """
    sin_nivel = Episodio.model_construct(
        tipo=TipoEpisodio.SOMNOLENCIA, inicio_ms=0, fin_ms=1_000, nivel=None
    )

    with pytest.raises(LibretoInvalido, match="sin nivel"):
        PAYLOAD_POR_TIPO[TipoEpisodio.SOMNOLENCIA](sin_nivel)


# ------------------------------------------------------------------------ las invariantes


def test_payload_por_tipo_cubre_todos_los_tipos() -> None:
    """Un tipo nuevo de episodio rompe acá, no en silencio como un detector que falla."""
    assert set(PAYLOAD_POR_TIPO) == set(TipoEpisodio)


def test_el_mismo_libreto_mide_igual_dos_veces(anotacion: Anotacion) -> None:
    """Los `event_id` son UUIDv7 con azar, así que la igualdad es de lo que se mide."""
    fidelidad = Fidelidad(latencia_ms=400, pierde=(3,), ciego=((120_000, 180_000),))
    uno = evaluar(reproducir(anotacion, fidelidad=fidelidad, inicio_del_clip=INICIO))
    otro = evaluar(reproducir(anotacion, fidelidad=fidelidad, inicio_del_clip=INICIO))

    assert uno.model_dump(exclude={"avisos"}) == otro.model_dump(exclude={"avisos"})


def test_la_corrida_sobrevive_al_disco(anotacion: Anotacion, tmp_path: Path) -> None:
    fidelidad = Fidelidad(latencia_ms=400, duplica=(0,), error_perclos=0.02)
    corrida = reproducir(anotacion, fidelidad=fidelidad, inicio_del_clip=INICIO)

    guardar_corrida(corrida, tmp_path / "simulada")
    vuelta: Corrida = cargar_corrida(tmp_path / "simulada")

    assert vuelta.procedencia is Procedencia.SIMULADOR
    assert evaluar(vuelta).a_markdown() == evaluar(corrida).a_markdown()
