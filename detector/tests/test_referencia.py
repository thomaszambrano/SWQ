"""La anotación de referencia tiene que rechazar lo que no se puede medir.

Una anotación mal hecha no produce un error: produce una métrica. Un episodio de cierre de
200 ms se cuenta como pérdida del detector cuando en realidad el contrato prohíbe emitir ese
evento; dos marcas solapadas del mismo hecho se cuentan dos veces. Por eso la anotación
valida fuerte, y por eso esto se prueba.
"""

import pytest
from pydantic import ValidationError

from swq_contracts import PAYLOADS, DrowsinessLevel
from swq_detector.harness import (
    KIND_ESPERADO,
    Anotacion,
    Denominador,
    Episodio,
    TipoEpisodio,
    VentanaPerclos,
)


def _cierre(inicio: int = 10_000, fin: int = 11_000) -> Episodio:
    return Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=inicio, fin_ms=fin)


def _anotacion(**extra: object) -> Anotacion:
    base: dict[str, object] = {"clip_id": "nocturno-01", "fps": 30.0, "duracion_ms": 120_000}
    return Anotacion.model_validate(base | extra)


# ------------------------------------------------------------------ el puente al contrato


def test_cada_tipo_de_episodio_apunta_a_un_tipo_de_evento_que_existe() -> None:
    """Si el contrato renombra un `kind`, esta prueba falla antes que las métricas mientan.

    Sin esto, un episodio quedaría imposible de emparejar para siempre y el reporte lo
    mostraría como pérdida del detector, que es exactamente la conclusión equivocada.
    """
    kinds = {str(payload.model_fields["kind"].default) for payload in PAYLOADS}
    assert set(TipoEpisodio) == set(KIND_ESPERADO)
    assert set(KIND_ESPERADO.values()) <= kinds


# ------------------------------------------------------------------------- denominadores


def test_sin_tiempo_de_conduccion_el_denominador_es_el_clip_completo() -> None:
    anotacion = _anotacion()
    assert anotacion.denominador is Denominador.CLIP_COMPLETO
    assert anotacion.denominador_ms == 120_000


def test_con_tiempo_de_conduccion_el_denominador_es_ese() -> None:
    anotacion = _anotacion(conduccion_ms=90_000)
    assert anotacion.denominador is Denominador.CONDUCCION_ANOTADA
    assert anotacion.denominador_ms == 90_000


def test_no_se_puede_conducir_mas_de_lo_que_dura_el_clip() -> None:
    with pytest.raises(ValidationError, match="mayor que la duración del clip"):
        _anotacion(conduccion_ms=130_000)


# ------------------------------------------------------------------------------ episodios


def test_un_episodio_que_no_dura_nada_se_rechaza() -> None:
    with pytest.raises(ValidationError):
        Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=5_000, fin_ms=5_000)


def test_un_cierre_mas_corto_que_el_minimo_del_contrato_se_rechaza() -> None:
    with pytest.raises(ValidationError, match="error de etiquetado"):
        Episodio(tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=5_000, fin_ms=5_200)


def test_el_nivel_solo_acompana_a_la_somnolencia() -> None:
    with pytest.raises(ValidationError, match="nivel"):
        Episodio(
            tipo=TipoEpisodio.CIERRE_PROLONGADO,
            inicio_ms=1_000,
            fin_ms=2_000,
            nivel=DrowsinessLevel.SEVERE,
        )
    with pytest.raises(ValidationError, match="nivel"):
        Episodio(tipo=TipoEpisodio.SOMNOLENCIA, inicio_ms=1_000, fin_ms=2_000)


def test_una_somnolencia_de_conductor_despierto_se_rechaza() -> None:
    with pytest.raises(ValidationError, match="despierto"):
        Episodio(
            tipo=TipoEpisodio.SOMNOLENCIA,
            inicio_ms=1_000,
            fin_ms=2_000,
            nivel=DrowsinessLevel.ALERT,
        )


def test_dos_marcas_del_mismo_tipo_no_se_pueden_solapar() -> None:
    with pytest.raises(ValidationError, match="se solapan"):
        _anotacion(episodios=(_cierre(10_000, 12_000), _cierre(11_000, 13_000)))


def test_marcas_de_tipos_distintos_si_se_solapan() -> None:
    """Un cierre de párpado dentro de un tramo de somnolencia es lo normal, no un error."""
    anotacion = _anotacion(
        episodios=(
            Episodio(
                tipo=TipoEpisodio.SOMNOLENCIA,
                inicio_ms=9_000,
                fin_ms=20_000,
                nivel=DrowsinessLevel.MODERATE,
            ),
            _cierre(10_000, 11_000),
        )
    )
    assert len(anotacion.episodios) == 2
    assert anotacion.episodios_de(TipoEpisodio.CIERRE_PROLONGADO) == (_cierre(10_000, 11_000),)


def test_un_episodio_fuera_del_clip_se_rechaza() -> None:
    with pytest.raises(ValidationError, match="y el clip dura"):
        _anotacion(episodios=(_cierre(119_000, 121_000),))


# ------------------------------------------------------------------------------- perclos


def test_las_ventanas_de_perclos_no_se_solapan_ni_se_salen() -> None:
    with pytest.raises(ValidationError, match="se solapan"):
        _anotacion(
            perclos=(
                VentanaPerclos(inicio_ms=0, fin_ms=60_000, valor=0.1),
                VentanaPerclos(inicio_ms=30_000, fin_ms=90_000, valor=0.2),
            )
        )
    with pytest.raises(ValidationError, match="y el clip dura"):
        _anotacion(perclos=(VentanaPerclos(inicio_ms=90_000, fin_ms=150_000, valor=0.2),))


def test_una_ventana_de_perclos_vacia_se_rechaza() -> None:
    with pytest.raises(ValidationError):
        VentanaPerclos(inicio_ms=1_000, fin_ms=1_000, valor=0.1)


# ----------------------------------------------------------------------------------- fps


@pytest.mark.parametrize(("fps", "permite"), [(15.0, False), (29.9, False), (30.0, True)])
def test_por_debajo_de_treinta_cuadros_no_se_mide_la_velocidad_de_apertura(
    fps: float, permite: bool
) -> None:
    assert _anotacion(fps=fps).permite_velocidad_de_apertura is permite
