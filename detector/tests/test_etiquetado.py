"""La hoja de marcas y lo que se deriva de ella.

Lo que se prueba acá es que la derivación sea una **regla** y no un criterio: las mismas
marcas tienen que dar siempre los mismos episodios y el mismo PERCLOS, y lo que no se puede
derivar —el nivel de somnolencia— tiene que negarse a salir de la nada.
"""

from pathlib import Path

import pytest
from pydantic import ValidationError

from swq_contracts import DrowsinessLevel
from swq_detector.harness import (
    ANOTACION,
    REAPERTURA_MINIMA_MS,
    UMBRAL_CIERRE_MS,
    UMBRAL_MIRADA_MS,
    Cierre,
    EtiquetadoInvalido,
    Hoja,
    TipoEpisodio,
    Tramo,
    anotacion_de_hoja,
    cargar_anotacion,
    episodios_de_cierre,
    episodios_de_mirada,
    leer_hoja,
    perclos_de_cierres,
    unir_cierres,
)
from swq_detector.harness.__main__ import main

HOJA = """\
# clip: nocturno-01
# fps: 30
# duracion_ms: 180000
# etiquetador: ana

conduccion\t0\t180000
perclos\t0\t120000
cierre\t10000\t10120
cierre\t45000\t46200
mirada\t70000\t73000
"""


def _hoja(**cambios: object) -> Hoja:
    campos: dict[str, object] = {
        "clip_id": "nocturno-01",
        "fps": 30.0,
        "duracion_ms": 180_000,
        "etiquetador": "ana",
    }
    return Hoja(**(campos | cambios))  # type: ignore[arg-type]


# ----------------------------------------------------------- de cierres a episodios


def test_un_cierre_mas_largo_que_el_umbral_es_un_episodio() -> None:
    episodios = episodios_de_cierre(
        (Cierre(inicio_ms=1_000, fin_ms=1_900), Cierre(inicio_ms=5_000, fin_ms=5_300)),
        UMBRAL_CIERRE_MS,
    )

    assert len(episodios) == 1
    assert episodios[0].tipo is TipoEpisodio.CIERRE_PROLONGADO
    assert episodios[0].inicio_ms == 1_000


def test_el_umbral_no_puede_bajar_del_minimo_del_contrato() -> None:
    """Un episodio de 250 ms no lo puede emparejar ningún evento legal: sería una pérdida fija."""
    with pytest.raises(EtiquetadoInvalido, match="pérdidas garantizadas"):
        episodios_de_cierre((Cierre(inicio_ms=0, fin_ms=250),), 250)


def test_un_parpadeo_en_medio_de_un_cierre_no_lo_parte_en_dos() -> None:
    """700 + 50 de ruido + 700 es un cierre de 1,45 s, no dos parpadeos largos."""
    unidos = unir_cierres(
        (Cierre(inicio_ms=0, fin_ms=700), Cierre(inicio_ms=750, fin_ms=1_450)),
        REAPERTURA_MINIMA_MS,
    )

    assert len(unidos) == 1
    assert unidos[0].duracion_ms == 1_450
    assert len(episodios_de_cierre(unidos, UMBRAL_CIERRE_MS)) == 1


def test_una_reapertura_de_verdad_si_parte_el_cierre() -> None:
    unidos = unir_cierres(
        (Cierre(inicio_ms=0, fin_ms=700), Cierre(inicio_ms=900, fin_ms=1_600)),
        REAPERTURA_MINIMA_MS,
    )

    assert len(unidos) == 2
    assert len(episodios_de_cierre(unidos, UMBRAL_CIERRE_MS)) == 0


def test_unir_cierres_no_depende_del_orden_en_que_se_escribieron() -> None:
    desordenados = (Cierre(inicio_ms=5_000, fin_ms=5_900), Cierre(inicio_ms=1_000, fin_ms=1_200))
    assert unir_cierres(desordenados, REAPERTURA_MINIMA_MS) == unir_cierres(
        tuple(reversed(desordenados)), REAPERTURA_MINIMA_MS
    )


# --------------------------------------------------------------- de cierres a PERCLOS


def test_el_perclos_es_la_fraccion_de_tiempo_cerrado_de_la_ventana() -> None:
    ventanas = perclos_de_cierres(
        (Cierre(inicio_ms=0, fin_ms=6_000),), (Tramo(inicio_ms=0, fin_ms=60_000),), 60
    )

    assert len(ventanas) == 1
    assert ventanas[0].valor == pytest.approx(0.1)


def test_un_cierre_a_caballo_de_dos_ventanas_se_reparte() -> None:
    ventanas = perclos_de_cierres(
        (Cierre(inicio_ms=58_000, fin_ms=62_000),), (Tramo(inicio_ms=0, fin_ms=120_000),), 60
    )

    assert ventanas[0].valor == pytest.approx(2_000 / 60_000)
    assert ventanas[1].valor == pytest.approx(2_000 / 60_000)


def test_fuera_de_un_tramo_marcado_no_hay_ventana() -> None:
    """Un PERCLOS de 0,0 donde nadie miró no es un dato: es un hueco con forma de dato."""
    ventanas = perclos_de_cierres(
        (Cierre(inicio_ms=10_000, fin_ms=11_000),), (Tramo(inicio_ms=0, fin_ms=60_000),), 60
    )

    assert [(v.inicio_ms, v.fin_ms) for v in ventanas] == [(0, 60_000)]


def test_la_ventana_incompleta_del_final_se_descarta() -> None:
    """Un PERCLOS sobre 12 s y uno sobre 60 s no son comparables, y el arnés compara rejillas."""
    ventanas = perclos_de_cierres((), (Tramo(inicio_ms=0, fin_ms=72_000),), 60)

    assert [(v.inicio_ms, v.fin_ms) for v in ventanas] == [(0, 60_000)]


def test_dos_marcas_del_mismo_cierre_no_lo_cuentan_dos_veces() -> None:
    ventanas = perclos_de_cierres(
        (Cierre(inicio_ms=0, fin_ms=6_000), Cierre(inicio_ms=3_000, fin_ms=6_000)),
        (Tramo(inicio_ms=0, fin_ms=60_000),),
        60,
    )

    assert ventanas[0].valor == pytest.approx(0.1)


# ------------------------------------------------------------- la hoja entera


def test_la_anotacion_sale_entera_de_las_marcas() -> None:
    anotacion = anotacion_de_hoja(leer_hoja(HOJA))

    assert anotacion.clip_id == "nocturno-01"
    assert anotacion.conduccion_ms == 180_000
    assert anotacion.etiquetadores == ("ana",)
    assert [e.tipo for e in anotacion.episodios] == [
        TipoEpisodio.CIERRE_PROLONGADO,
        TipoEpisodio.MIRADA_FUERA_DE_VIA,
    ]
    assert len(anotacion.perclos) == 2
    assert anotacion.perclos[0].valor == pytest.approx((120 + 1_200) / 60_000)
    assert anotacion.perclos[1].valor == 0.0


def test_el_parpadeo_corto_cuenta_para_el_perclos_y_no_para_los_episodios() -> None:
    """Es la razón de tener dos derivaciones de la misma marca y no una."""
    anotacion = anotacion_de_hoja(leer_hoja(HOJA))

    cierres = [e for e in anotacion.episodios if e.tipo is TipoEpisodio.CIERRE_PROLONGADO]
    assert [e.inicio_ms for e in cierres] == [45_000]
    assert anotacion.perclos[0].valor > 0.0


def test_sin_marcas_de_conduccion_el_denominador_es_el_clip() -> None:
    assert _hoja().conduccion_ms is None
    assert anotacion_de_hoja(_hoja()).conduccion_ms is None


def test_la_conduccion_es_la_suma_de_los_tramos() -> None:
    hoja = _hoja(
        conduccion=(Tramo(inicio_ms=0, fin_ms=60_000), Tramo(inicio_ms=100_000, fin_ms=150_000))
    )
    assert hoja.conduccion_ms == 110_000


def test_la_misma_hoja_da_siempre_la_misma_anotacion() -> None:
    assert anotacion_de_hoja(leer_hoja(HOJA)) == anotacion_de_hoja(leer_hoja(HOJA))


# ---------------------------------------------------- lo que se niega a derivarse


def test_la_somnolencia_sin_fuente_no_se_admite() -> None:
    """Nadie ve un nivel de KSS en la cara de un video (ADR 022)."""
    with pytest.raises(ValidationError, match="fuente_somnolencia"):
        _hoja(somnolencia=((Tramo(inicio_ms=0, fin_ms=30_000), DrowsinessLevel.MODERATE),))


def test_la_somnolencia_con_fuente_declarada_si() -> None:
    hoja = _hoja(
        fuente_somnolencia="KSS autoevaluado cada 10 min",
        somnolencia=((Tramo(inicio_ms=0, fin_ms=30_000), DrowsinessLevel.SEVERE),),
    )
    episodio = anotacion_de_hoja(hoja).episodios[0]

    assert episodio.tipo is TipoEpisodio.SOMNOLENCIA
    assert episodio.nivel is DrowsinessLevel.SEVERE


def test_un_vistazo_al_espejo_no_es_un_episodio() -> None:
    """La regla de producto no entra en la referencia: entra como umbral declarado."""
    hoja = _hoja(
        miradas=(Tramo(inicio_ms=10_000, fin_ms=10_600), Tramo(inicio_ms=20_000, fin_ms=23_000))
    )
    episodios = anotacion_de_hoja(hoja).episodios

    assert [e.inicio_ms for e in episodios] == [20_000]
    assert len(anotacion_de_hoja(_hoja(**{**dict(hoja), "umbral_mirada_ms": 500})).episodios) == 2


def test_el_umbral_de_mirada_no_puede_bajar_del_minimo_del_contrato() -> None:
    with pytest.raises(EtiquetadoInvalido, match="pérdidas garantizadas"):
        episodios_de_mirada((Tramo(inicio_ms=0, fin_ms=150),), 150)


def test_dos_miradas_que_se_pisan_son_dos_marcas_del_mismo_hecho() -> None:
    with pytest.raises(EtiquetadoInvalido, match="no forman una anotación válida"):
        anotacion_de_hoja(
            _hoja(
                miradas=(
                    Tramo(inicio_ms=10_000, fin_ms=14_000),
                    Tramo(inicio_ms=13_000, fin_ms=16_000),
                )
            )
        )


def test_una_marca_fuera_del_clip_no_se_admite() -> None:
    with pytest.raises(ValidationError, match="el clip dura"):
        _hoja(miradas=(Tramo(inicio_ms=179_000, fin_ms=181_000),))


# ------------------------------------------------------------------ leer la hoja


def test_a_la_hoja_le_faltan_cabeceras() -> None:
    with pytest.raises(EtiquetadoInvalido, match="faltan cabeceras: etiquetador"):
        leer_hoja("# clip: x\n# fps: 30\n# duracion_ms: 60000\n")


def test_una_cabecera_inventada_se_rechaza() -> None:
    with pytest.raises(EtiquetadoInvalido, match="no es una cabecera"):
        leer_hoja(HOJA + "# tolerancia: 1500\n")


def test_una_cabecera_repetida_se_rechaza() -> None:
    with pytest.raises(EtiquetadoInvalido, match="dos veces"):
        leer_hoja(HOJA + "# fps: 15\n")


def test_una_marca_que_no_existe_dice_cuales_hay() -> None:
    with pytest.raises(EtiquetadoInvalido, match="`bostezo` no es una marca"):
        leer_hoja(HOJA + "bostezo\t1000\t2000\n")


def test_una_marca_sin_sus_tres_columnas_dice_la_linea() -> None:
    with pytest.raises(EtiquetadoInvalido, match="línea 11"):
        leer_hoja(HOJA + "cierre\t1000\n")


def test_un_milisegundo_que_no_es_un_numero_dice_la_linea() -> None:
    with pytest.raises(EtiquetadoInvalido, match="línea 11: `diez` no es un entero"):
        leer_hoja(HOJA + "cierre\tdiez\t2000\n")


def test_la_somnolencia_sin_nivel_no_se_puede_leer() -> None:
    with pytest.raises(EtiquetadoInvalido, match="cuarta"):
        leer_hoja(HOJA + "somnolencia\t1000\t2000\n")


def test_un_nivel_inventado_dice_cuales_hay() -> None:
    with pytest.raises(EtiquetadoInvalido, match="`dormido` no es un nivel"):
        leer_hoja(HOJA + "somnolencia\t1000\t2000\tdormido\n")


def test_las_cabeceras_opcionales_tienen_valor_por_omision() -> None:
    hoja = leer_hoja(HOJA)

    assert hoja.umbral_cierre_ms == UMBRAL_CIERRE_MS
    assert hoja.umbral_mirada_ms == UMBRAL_MIRADA_MS
    assert hoja.ventana_perclos_s == 60
    assert hoja.fuente_somnolencia is None


def test_la_hoja_puede_declarar_otro_umbral_y_queda_escrito_en_ella() -> None:
    hoja = leer_hoja(HOJA + "# umbral_cierre_ms: 500\n")

    assert hoja.umbral_cierre_ms == 500
    assert len(anotacion_de_hoja(hoja).episodios) == 2


def test_las_lineas_en_blanco_y_el_orden_de_las_marcas_dan_igual() -> None:
    revuelta = "\n".join(reversed(HOJA.splitlines())) + "\n"
    assert anotacion_de_hoja(leer_hoja(revuelta)) == anotacion_de_hoja(leer_hoja(HOJA))


# ------------------------------------------------------------------------- el CLI


def test_el_cli_escribe_la_anotacion(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    marcas, anotacion = tmp_path / "ana.txt", tmp_path / "corrida" / ANOTACION
    marcas.write_text(HOJA, encoding="utf-8")

    assert main(["etiquetar", str(marcas), str(anotacion)]) == 0

    assert cargar_anotacion(anotacion) == anotacion_de_hoja(leer_hoja(HOJA))
    assert "2 episodios" in capsys.readouterr().out


def test_el_cli_dice_que_linea_de_la_hoja_esta_mal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    marcas = tmp_path / "ana.txt"
    marcas.write_text(HOJA + "bostezo\t1000\t2000\n", encoding="utf-8")

    assert main(["etiquetar", str(marcas), str(tmp_path / ANOTACION)]) == 1
    assert "no es una marca" in capsys.readouterr().err


# ------------------------------------------------------- el ejemplo del documento

CRITERIO = Path(__file__).resolve().parents[2] / "docs" / "ETIQUETADO.md"


def _hoja_de_ejemplo(documento: Path = CRITERIO) -> str:
    """El primer bloque de código de `ETIQUETADO.md`, que es la hoja de ejemplo."""
    lineas = documento.read_text(encoding="utf-8").splitlines()
    abre = lineas.index("```")
    cierra = lineas.index("```", abre + 1)
    return "\n".join(lineas[abre + 1 : cierra]) + "\n"


def test_la_hoja_de_ejemplo_del_criterio_se_lee_y_se_convierte() -> None:
    """Un ejemplo que no compila es peor que no tenerlo: alguien lo copia."""
    hoja = leer_hoja(_hoja_de_ejemplo())

    assert hoja.clip_id == "nocturno-01"
    assert hoja.etiquetador == "ana"
    assert hoja.conduccion_ms == 540_000

    anotacion = anotacion_de_hoja(hoja)

    assert [e.tipo for e in anotacion.episodios] == [
        TipoEpisodio.CIERRE_PROLONGADO,
        TipoEpisodio.MIRADA_FUERA_DE_VIA,
    ]
    assert len(anotacion.perclos) == 2
