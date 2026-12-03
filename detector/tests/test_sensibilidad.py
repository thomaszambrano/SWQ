"""El barrido de tolerancias dice cuánto de la cifra la decide la constante del ADR 019.

Estas pruebas no preguntan cuál es la tolerancia correcta —ese número no existe hasta que
haya clips doblemente etiquetados—. Preguntan lo otro: que el barrido vea el escalón cuando
lo hay, y que no invente uno cuando no lo hay. Las dos cosas se declaran con un libreto, así
que la respuesta se conoce antes de correr el emparejador.
"""

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from swq_contracts import DrowsinessLevel
from swq_detector.harness import (
    SALTO_QUE_IMPORTA,
    TOLERANCIA_MS,
    TOLERANCIAS,
    Anotacion,
    Episodio,
    Fidelidad,
    Punto,
    Sensibilidad,
    TipoEpisodio,
    barrido,
    reproducir,
)

INICIO = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
CORTOS_MS = 1_000
"""Episodios de un segundo: con ellos la latencia decide sola si el evento cae adentro."""


def _anotacion(episodios: tuple[Episodio, ...]) -> Anotacion:
    return Anotacion(
        clip_id="barrido-01",
        fps=30.0,
        duracion_ms=600_000,
        conduccion_ms=540_000,
        episodios=episodios,
    )


@pytest.fixture
def cortos() -> Anotacion:
    return _anotacion(
        (
            Episodio(
                tipo=TipoEpisodio.CIERRE_PROLONGADO,
                inicio_ms=10_000,
                fin_ms=10_000 + CORTOS_MS,
            ),
            Episodio(
                tipo=TipoEpisodio.MIRADA_FUERA_DE_VIA,
                inicio_ms=100_000,
                fin_ms=100_000 + CORTOS_MS,
            ),
            Episodio(
                tipo=TipoEpisodio.SOMNOLENCIA,
                inicio_ms=200_000,
                fin_ms=200_000 + CORTOS_MS,
                nivel=DrowsinessLevel.MODERATE,
            ),
        )
    )


# ----------------------------------------------------------------- el escalón que sí está


def test_una_latencia_mayor_que_el_episodio_parte_el_barrido_en_dos(cortos: Anotacion) -> None:
    """2 s de latencia sobre episodios de 1 s: por debajo de ±1000 ms no empareja nada."""
    corrida = reproducir(cortos, fidelidad=Fidelidad(latencia_ms=2_000), inicio_del_clip=INICIO)

    tasas = {p.tolerancia_ms: p.tasa_de_deteccion for p in barrido(corrida).puntos}

    assert tasas[250] == 0.0
    assert tasas[500] == 0.0
    assert tasas[1_000] == 1.0
    assert tasas[TOLERANCIA_MS] == 1.0


def test_el_escalon_se_declara_como_que_la_constante_decide_la_cifra(cortos: Anotacion) -> None:
    corrida = reproducir(cortos, fidelidad=Fidelidad(latencia_ms=2_000), inicio_del_clip=INICIO)

    sensibilidad = barrido(corrida)

    assert sensibilidad.salto_maximo == 1.0
    assert sensibilidad.recorrido == 1.0
    assert sensibilidad.la_constante_decide_la_cifra
    assert "la constante decide la cifra" in sensibilidad.a_markdown()


def test_lo_que_no_empareja_queda_como_falso_y_no_desaparece(cortos: Anotacion) -> None:
    """Bajar la tolerancia no borra eventos: los mueve de detectados a falsos."""
    corrida = reproducir(cortos, fidelidad=Fidelidad(latencia_ms=2_000), inicio_del_clip=INICIO)

    puntos = {p.tolerancia_ms: p for p in barrido(corrida).puntos}

    assert puntos[250].detectados == 0
    assert puntos[250].falsos == len(cortos.episodios)
    assert puntos[5_000].detectados == len(cortos.episodios)
    assert puntos[5_000].falsos == 0


# ------------------------------------------------------------------ el escalón que no está


def test_una_latencia_que_cabe_en_el_episodio_deja_el_barrido_plano(cortos: Anotacion) -> None:
    corrida = reproducir(cortos, fidelidad=Fidelidad(latencia_ms=400), inicio_del_clip=INICIO)

    sensibilidad = barrido(corrida)

    assert sensibilidad.recorrido == 0.0
    assert sensibilidad.salto_maximo == 0.0
    assert not sensibilidad.la_constante_decide_la_cifra
    assert "no decide la cifra" in sensibilidad.a_markdown()


def test_un_clip_sin_episodios_no_tiene_tasa_que_mover() -> None:
    corrida = reproducir(
        _anotacion(()),
        fidelidad=Fidelidad(falsas_alarmas_ms=(120_000,)),
        inicio_del_clip=INICIO,
    )

    sensibilidad = barrido(corrida)

    assert sensibilidad.recorrido is None
    assert sensibilidad.salto_maximo is None
    assert not sensibilidad.la_constante_decide_la_cifra
    assert all(punto.falsos == 1 for punto in sensibilidad.puntos)
    assert "no tiene episodios etiquetados" in sensibilidad.a_markdown()


# ------------------------------------------------------------------------ forma del barrido


def test_el_barrido_ordena_las_tolerancias_y_no_repite(cortos: Anotacion) -> None:
    corrida = reproducir(cortos, inicio_del_clip=INICIO)

    puntos = barrido(corrida, (3_000, 250, 3_000, 250, 1_000)).puntos

    assert [p.tolerancia_ms for p in puntos] == [250, 1_000, 3_000]


def test_un_barrido_de_una_sola_tolerancia_no_es_un_barrido(cortos: Anotacion) -> None:
    corrida = reproducir(cortos, inicio_del_clip=INICIO)

    with pytest.raises(ValueError, match="al menos dos tolerancias distintas"):
        barrido(corrida, (TOLERANCIA_MS, TOLERANCIA_MS))


def test_la_tolerancia_vigente_de_la_corrida_queda_marcada(cortos: Anotacion) -> None:
    corrida = reproducir(cortos, tolerancia_ms=1_000, inicio_del_clip=INICIO)

    sensibilidad = barrido(corrida)

    assert sensibilidad.vigente_ms == 1_000
    assert "±1000 ms ←" in sensibilidad.a_markdown()


def test_el_barrido_por_omision_incluye_la_constante_vigente() -> None:
    assert TOLERANCIA_MS in TOLERANCIAS
    assert len(set(TOLERANCIAS)) == len(TOLERANCIAS)
    assert list(TOLERANCIAS) == sorted(TOLERANCIAS)


def test_el_markdown_repite_que_esto_no_mide_la_tolerancia_correcta(cortos: Anotacion) -> None:
    """El aviso del ADR 019 viaja con la tabla, no sólo en el docstring del módulo."""
    markdown = barrido(reproducir(cortos, inicio_del_clip=INICIO)).a_markdown()

    assert "Esto no mide la tolerancia correcta" in markdown
    assert "describe el libreto, no un detector" in markdown


def test_el_umbral_de_aviso_es_el_que_declara_el_modulo() -> None:
    debajo = Sensibilidad(
        clip_id="barrido-01",
        vigente_ms=TOLERANCIA_MS,
        puntos=(
            Punto(tolerancia_ms=500, detectados=95, perdidos=5, duplicados=0, falsos=0),
            Punto(tolerancia_ms=1_500, detectados=99, perdidos=1, duplicados=0, falsos=0),
        ),
    )
    justo = Sensibilidad(
        clip_id="barrido-01",
        vigente_ms=TOLERANCIA_MS,
        puntos=(
            Punto(tolerancia_ms=500, detectados=95, perdidos=5, duplicados=0, falsos=0),
            Punto(tolerancia_ms=1_500, detectados=100, perdidos=0, duplicados=0, falsos=0),
        ),
    )

    assert debajo.salto_maximo == pytest.approx(0.04)
    assert not debajo.la_constante_decide_la_cifra
    assert justo.salto_maximo == pytest.approx(SALTO_QUE_IMPORTA)
    assert justo.la_constante_decide_la_cifra


def test_una_sensibilidad_de_un_solo_punto_no_se_puede_construir() -> None:
    with pytest.raises(ValidationError):
        Sensibilidad(
            clip_id="barrido-01",
            vigente_ms=TOLERANCIA_MS,
            puntos=(Punto(tolerancia_ms=500, detectados=1, perdidos=0, duplicados=0, falsos=0),),
        )
