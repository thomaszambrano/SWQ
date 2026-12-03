"""El acuerdo entre dos etiquetados: lo que mide a la referencia, no al detector.

De acá sale el número que cierra la decisión abierta del ADR 019 —cuánta tolerancia de
emparejamiento es correcta— y por eso la propiedad que más pruebas tiene es la que se niega
a dar ese número cuando hay pocos pares.
"""

import pytest

from swq_contracts import DrowsinessLevel
from swq_detector.harness import (
    PARES_MINIMOS,
    SOLAPE_MINIMO,
    Acuerdo,
    Anotacion,
    Episodio,
    Par,
    TipoEpisodio,
    comparar_anotaciones,
    iou,
)

DURACION = 120_000


def _cierre(inicio: int, fin: int) -> Episodio:
    return Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=inicio, fin_ms=fin)


def _mirada(inicio: int, fin: int) -> Episodio:
    return Episodio(tipo=TipoEpisodio.MIRADA_FUERA_DE_VIA, inicio_ms=inicio, fin_ms=fin)


def _somnolencia(inicio: int, fin: int, nivel: DrowsinessLevel) -> Episodio:
    return Episodio(tipo=TipoEpisodio.SOMNOLENCIA, inicio_ms=inicio, fin_ms=fin, nivel=nivel)


def _anotacion(quien: str, *episodios: Episodio, **extra: object) -> Anotacion:
    base: dict[str, object] = {
        "clip_id": "nocturno-01",
        "fps": 30.0,
        "duracion_ms": DURACION,
        "episodios": episodios,
        "etiquetadores": (quien,),
    }
    return Anotacion.model_validate(base | extra)


# ------------------------------------------------------------------------ el solape


def test_dos_tramos_que_no_se_pisan_no_tienen_solape() -> None:
    assert iou(_cierre(10_000, 11_000), _cierre(20_000, 21_000)) == 0.0


def test_dos_tramos_que_se_tocan_en_un_punto_tampoco() -> None:
    """Un fin igual a un inicio no es solape: es el instante siguiente."""
    assert iou(_cierre(10_000, 11_000), _cierre(11_000, 12_000)) == 0.0


def test_el_mismo_tramo_da_solape_completo() -> None:
    assert iou(_cierre(10_000, 11_000), _cierre(10_000, 11_000)) == 1.0


def test_el_solape_es_interseccion_sobre_union() -> None:
    """500 de intersección sobre 1.500 de unión."""
    assert iou(_cierre(10_000, 11_000), _cierre(10_500, 11_500)) == pytest.approx(1 / 3)


# ------------------------------------------------------------------- el emparejamiento


def test_dos_etiquetados_identicos_coinciden_en_todo() -> None:
    uno = _anotacion("ana", _cierre(10_000, 11_000), _mirada(40_000, 42_000))
    otro = _anotacion("beto", _cierre(10_000, 11_000), _mirada(40_000, 42_000))
    acuerdo = comparar_anotaciones(uno, otro)

    assert len(acuerdo.pares) == 2
    assert (acuerdo.solo_en_a, acuerdo.solo_en_b) == ((), ())
    assert acuerdo.jaccard == 1.0
    assert acuerdo.iou_medio == 1.0
    assert acuerdo.desfases_ms == (0, 0)


def test_la_misma_marca_corrida_300_ms_sigue_siendo_la_misma_marca() -> None:
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 11_000)),
        _anotacion("beto", _cierre(10_300, 11_300)),
    )
    assert len(acuerdo.pares) == 1
    assert acuerdo.pares[0].desfase_inicio_ms == 300


def test_el_desfase_tiene_signo() -> None:
    """Negativo si el segundo marcó antes. Un desacuerdo sistemático se ve en el signo."""
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 11_000)),
        _anotacion("beto", _cierre(9_600, 10_600)),
    )
    assert acuerdo.pares[0].desfase_inicio_ms == -400


def test_dos_tramos_que_apenas_se_pisan_no_son_la_misma_marca() -> None:
    """Un cierre de 1 s y otro de 4 s que empiezan cerca no son el mismo hecho."""
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 11_000)),
        _anotacion("beto", _cierre(10_500, 14_500)),
    )
    assert acuerdo.pares == ()
    assert (len(acuerdo.solo_en_a), len(acuerdo.solo_en_b)) == (1, 1)
    assert acuerdo.jaccard == 0.0


def test_el_umbral_de_solape_se_puede_bajar() -> None:
    uno, otro = (
        _anotacion("ana", _cierre(10_000, 11_000)),
        _anotacion("beto", _cierre(10_500, 14_500)),
    )
    assert comparar_anotaciones(uno, otro, solape_minimo=0.1).pares != ()


def test_dos_tipos_distintos_no_se_emparejan_aunque_coincidan_en_el_tiempo() -> None:
    """Que los dos hayan visto algo en el mismo segundo no es que hayan visto lo mismo."""
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 11_000)),
        _anotacion("beto", _mirada(10_000, 11_000)),
    )
    assert acuerdo.pares == ()
    assert acuerdo.jaccard == 0.0


def test_una_marca_sola_se_empareja_con_la_que_mas_se_le_pisa() -> None:
    """Un cierre largo contra dos cortos: gana el de más solape, no el primero del archivo.

    Las dos candidatas pasan el umbral (0,3 y 0,6), así que si el emparejamiento tomara la
    primera que encuentra, el par sería el de 10.000 y el desfase saldría 0.
    """
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 20_000)),
        _anotacion("beto", _cierre(10_000, 13_000), _cierre(13_000, 19_000)),
    )
    assert len(acuerdo.pares) == 1
    assert acuerdo.pares[0].inicio_b_ms == 13_000
    assert acuerdo.pares[0].iou == pytest.approx(0.6)
    assert acuerdo.solo_en_b == (_cierre(10_000, 13_000),)


def test_una_marca_no_puede_emparejarse_dos_veces() -> None:
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 11_000), _cierre(11_200, 12_200)),
        _anotacion("beto", _cierre(10_100, 11_100)),
    )
    assert len(acuerdo.pares) == 1
    assert acuerdo.solo_en_a == (_cierre(11_200, 12_200),)


def test_una_marca_que_sólo_vio_uno_queda_del_lado_de_quien_la_vio() -> None:
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 11_000), _mirada(40_000, 42_000)),
        _anotacion("beto", _cierre(10_000, 11_000)),
    )
    assert acuerdo.solo_en_a == (_mirada(40_000, 42_000),)
    assert acuerdo.solo_en_b == ()
    assert acuerdo.jaccard == pytest.approx(0.5)


def test_un_clip_que_nadie_etiqueto_no_tiene_acuerdo_que_medir() -> None:
    """Dos archivos vacíos no son acuerdo perfecto: no son nada."""
    acuerdo = comparar_anotaciones(_anotacion("ana"), _anotacion("beto"))
    assert acuerdo.total == 0
    assert acuerdo.jaccard is None
    assert acuerdo.iou_medio is None
    assert acuerdo.desfase_p95_ms is None
    assert acuerdo.tolerancia_sugerida_ms is None


# ---------------------------------------------------------------------- el nivel


def test_el_mismo_episodio_con_dos_niveles_se_cuenta_como_desacuerdo_de_nivel() -> None:
    """Coinciden en que hubo somnolencia y no en cuánta. Es un par, con una marca encima."""
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _somnolencia(60_000, 70_000, DrowsinessLevel.MODERATE)),
        _anotacion("beto", _somnolencia(60_000, 70_000, DrowsinessLevel.SEVERE)),
    )
    assert len(acuerdo.pares) == 1
    assert acuerdo.niveles_distintos == 1


def test_el_mismo_nivel_no_cuenta_como_desacuerdo() -> None:
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _somnolencia(60_000, 70_000, DrowsinessLevel.MODERATE)),
        _anotacion("beto", _somnolencia(60_200, 70_200, DrowsinessLevel.MODERATE)),
    )
    assert acuerdo.niveles_distintos == 0


def test_los_tipos_sin_nivel_nunca_cuentan_como_desacuerdo_de_nivel() -> None:
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 11_000)),
        _anotacion("beto", _cierre(10_000, 11_000)),
    )
    assert acuerdo.niveles_distintos == 0


# --------------------------------------------------- la tolerancia que pide el ADR 019


def _n_pares(desfases: list[int]) -> Acuerdo:
    """Un etiquetado con un cierre por minuto y el otro corrido por los desfases dados."""
    paso = 5_000
    uno = _anotacion(
        "ana", *[_cierre(paso * (i + 1), paso * (i + 1) + 1_000) for i in range(len(desfases))]
    )
    otro = _anotacion(
        "beto",
        *[_cierre(paso * (i + 1) + d, paso * (i + 1) + d + 1_000) for i, d in enumerate(desfases)],
    )
    return comparar_anotaciones(uno, otro)


def test_con_pocos_pares_no_se_sugiere_tolerancia() -> None:
    """Un p95 sobre cuatro valores es el máximo, y el máximo de cuatro no es una dispersión."""
    acuerdo = _n_pares([0, 100, 200, 300])
    assert len(acuerdo.pares) == PARES_MINIMOS - 1
    assert acuerdo.desfase_p95_ms == 300
    assert acuerdo.tolerancia_sugerida_ms is None


def test_con_pares_suficientes_la_tolerancia_sale_del_p95() -> None:
    acuerdo = _n_pares([0, 100, 200, 300, 420])
    assert len(acuerdo.pares) == PARES_MINIMOS
    assert acuerdo.desfase_p95_ms == 420
    assert acuerdo.tolerancia_sugerida_ms == 500


def test_la_tolerancia_sugerida_usa_el_desfase_absoluto() -> None:
    """Marcar 400 ms antes es tan desacuerdo como marcar 400 ms después."""
    acuerdo = _n_pares([0, -100, 200, -300, -420])
    assert acuerdo.desfase_p95_ms == 420
    assert acuerdo.tolerancia_sugerida_ms == 500


def test_un_desfase_que_cae_justo_en_los_100_ms_no_se_redondea_hacia_arriba() -> None:
    acuerdo = _n_pares([0, 100, 200, 300, 400])
    assert acuerdo.tolerancia_sugerida_ms == 400


# ------------------------------------------------------------------ lo que se niega a medir


def test_dos_clips_distintos_no_se_comparan() -> None:
    with pytest.raises(ValueError, match="no mide a nadie"):
        comparar_anotaciones(
            _anotacion("ana", clip_id="nocturno-01"),
            _anotacion("beto", clip_id="nocturno-02"),
        )


def test_el_mismo_clip_con_otra_duracion_no_es_el_mismo_archivo() -> None:
    """Si uno etiquetó el clip recortado, el desacuerdo no es entre personas."""
    with pytest.raises(ValueError, match="no es el mismo archivo"):
        comparar_anotaciones(_anotacion("ana"), _anotacion("beto", duracion_ms=90_000))


def test_el_mismo_clip_a_otros_fps_tampoco() -> None:
    with pytest.raises(ValueError, match="no es el mismo archivo"):
        comparar_anotaciones(_anotacion("ana"), _anotacion("beto", fps=15.0))


def test_un_etiquetado_sin_autor_no_sirve_para_medir_acuerdo() -> None:
    with pytest.raises(ValueError, match="una sola persona"):
        comparar_anotaciones(_anotacion("ana", etiquetadores=()), _anotacion("beto"))


def test_un_etiquetado_a_cuatro_manos_tampoco() -> None:
    """Si dos personas llenaron el mismo archivo, el acuerdo ya está dentro del archivo."""
    with pytest.raises(ValueError, match="una sola persona"):
        comparar_anotaciones(_anotacion("ana", etiquetadores=("ana", "beto")), _anotacion("beto"))


def test_nadie_mide_su_acuerdo_consigo_mismo() -> None:
    with pytest.raises(ValueError, match="consigo mismo"):
        comparar_anotaciones(_anotacion("ana"), _anotacion("ana"))


# ------------------------------------------------------------------------- el markdown


def test_el_markdown_dice_cuando_no_hay_tolerancia_que_sugerir() -> None:
    markdown = _n_pares([0, 100]).a_markdown()
    assert "no se sugiere tolerancia" in markdown
    assert "ADR 019" in markdown


def test_el_markdown_lleva_la_tolerancia_sugerida_cuando_hay_pares() -> None:
    markdown = _n_pares([0, 100, 200, 300, 420]).a_markdown()
    assert "**Tolerancia sugerida: 500 ms**" in markdown
    assert "`ana` contra `beto`" in markdown
    assert f"solape mínimo {SOLAPE_MINIMO:.2f}".replace(".", ",") in markdown


def test_el_markdown_de_un_clip_vacio_no_inventa_numeros() -> None:
    markdown = comparar_anotaciones(_anotacion("ana"), _anotacion("beto")).a_markdown()
    assert "| Jaccard | — |" in markdown
    assert "| IoU medio de los pares | — |" in markdown


# -------------------------------------------------------------------- pares por tipo


def test_los_pares_se_pueden_pedir_por_tipo() -> None:
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _cierre(10_000, 11_000), _mirada(40_000, 42_000)),
        _anotacion("beto", _cierre(10_000, 11_000), _mirada(40_000, 42_000)),
    )
    assert len(acuerdo.pares_de(TipoEpisodio.CIERRE_PROLONGADO)) == 1
    assert len(acuerdo.pares_de(TipoEpisodio.PERCLOS_ALTO)) == 0


def test_los_pares_salen_en_orden_de_clip() -> None:
    acuerdo = comparar_anotaciones(
        _anotacion("ana", _mirada(40_000, 42_000), _cierre(10_000, 11_000)),
        _anotacion("beto", _mirada(40_000, 42_000), _cierre(10_000, 11_000)),
    )
    assert [p.inicio_a_ms for p in acuerdo.pares] == [10_000, 40_000]


def test_un_par_con_solape_cero_no_se_puede_construir() -> None:
    """La regla como tipo: un par es, por definición, dos marcas que se pisan."""
    with pytest.raises(ValueError, match="iou"):
        Par(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_a_ms=0, inicio_b_ms=0, iou=0.0)
