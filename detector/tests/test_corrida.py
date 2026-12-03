"""La corrida rechaza las piezas que no corresponden entre sí.

Todo lo de acá es un bug del productor del stream, no del detector. Si la corrida los deja
pasar, se convierten en una métrica que nadie puede auditar después: la tasa sale, se ve
razonable, y mezcla dos versiones del detector o dos equipos.
"""

from datetime import timedelta

import pytest
from pydantic import ValidationError

from swq_contracts import Event
from swq_detector.harness import Anotacion, Corrida, Procedencia

from conftest import DETECTOR, INICIO, UMBRALES, Fabrica

ANOTACION = Anotacion(clip_id="nocturno-01", fps=30.0, duracion_ms=120_000)


def _corrida(*eventos: Event, **extra: object) -> Corrida:
    base: dict[str, object] = {
        "anotacion": ANOTACION,
        "eventos": eventos,
        "inicio_del_clip": INICIO,
        "procedencia": Procedencia.CLIP_REAL,
        "detector_version": DETECTOR,
        "thresholds_version": UMBRALES,
    }
    return Corrida.model_validate(base | extra)


def test_una_corrida_coherente_se_acepta(fabrica: Fabrica) -> None:
    corrida = _corrida(fabrica.cierre(10_000), fabrica.cierre(20_000))
    assert len(corrida.eventos) == 2
    assert corrida.tolerancia_ms == 1_500


def test_un_hueco_en_la_secuencia_es_un_evento_perdido_antes_de_guardarlo(
    fabrica: Fabrica,
) -> None:
    primero, _, tercero = (fabrica.cierre(10_000 * i) for i in (1, 2, 3))
    with pytest.raises(ValidationError, match="no una pérdida de red"):
        _corrida(primero, tercero)


def test_los_eventos_desordenados_se_rechazan(fabrica: Fabrica) -> None:
    primero, segundo = fabrica.cierre(10_000), fabrica.cierre(20_000)
    with pytest.raises(ValidationError, match="ordenados por seq"):
        _corrida(segundo, primero)


def test_un_clip_lo_graba_una_camara(fabrica: Fabrica) -> None:
    with pytest.raises(ValidationError, match="Un clip lo graba una cámara"):
        _corrida(
            fabrica.cierre(10_000),
            fabrica.cierre(20_000, device_id="dev_fedcba9876543210"),
        )


def test_una_tasa_no_puede_mezclar_dos_versiones_del_detector(fabrica: Fabrica) -> None:
    with pytest.raises(ValidationError, match="dos versiones no se puede comparar"):
        _corrida(fabrica.cierre(10_000), fabrica.cierre(20_000, detector_version="0.2.0"))


def test_tampoco_dos_versiones_de_umbrales(fabrica: Fabrica) -> None:
    with pytest.raises(ValidationError, match="dos versiones no se puede comparar"):
        _corrida(fabrica.cierre(10_000), fabrica.cierre(20_000, thresholds_version="0.2.0"))


def test_el_reloj_monotono_no_retrocede(fabrica: Fabrica) -> None:
    with pytest.raises(ValidationError, match="el reloj monótono no retrocede"):
        _corrida(fabrica.cierre(20_000), fabrica.cierre(30_000, uptime_ms=5_000))


def test_un_reloj_de_pared_que_contradice_al_monotono_invalida_los_offsets(
    fabrica: Fabrica,
) -> None:
    """Los offsets del arnés salen de `occurred_at`. Si ese orden no es el real, no miden nada."""
    with pytest.raises(ValidationError, match="contradice al monótono"):
        _corrida(
            fabrica.cierre(20_000),
            fabrica.cierre(30_000, occurred_at=INICIO + timedelta(seconds=5)),
        )


def test_la_version_tiene_que_parecer_una_version(fabrica: Fabrica) -> None:
    with pytest.raises(ValidationError):
        _corrida(fabrica.cierre(10_000), detector_version="main")


def test_la_procedencia_no_tiene_valor_por_omision(fabrica: Fabrica) -> None:
    """Olvidarla tendría que ser imposible, no asumirse como clip real (ADR 012)."""
    with pytest.raises(ValidationError):
        Corrida.model_validate(
            {
                "anotacion": ANOTACION,
                "eventos": (fabrica.cierre(10_000),),
                "inicio_del_clip": INICIO,
                "detector_version": DETECTOR,
                "thresholds_version": UMBRALES,
            }
        )
