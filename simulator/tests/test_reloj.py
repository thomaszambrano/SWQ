"""El reloj del equipo simulado: el monótono no retrocede, el de pared sí."""

from datetime import UTC, datetime, timedelta

import pytest

from swq_simulator import Reloj, RelojInconsistente, reloj_de


def test_el_uptime_empieza_en_cero_y_avanza() -> None:
    reloj = reloj_de()
    assert reloj.uptime_ms == 0
    reloj.avanzar(1_500)
    reloj.avanzar(500)
    assert reloj.uptime_ms == 2_000


def test_avanzar_cero_es_legal() -> None:
    """Emitir dos eventos en el mismo milisegundo pasa, y no es una inconsistencia."""
    reloj = reloj_de()
    reloj.avanzar(0)
    assert reloj.uptime_ms == 0


def test_el_monotono_no_retrocede() -> None:
    reloj = reloj_de()
    reloj.avanzar(10_000)
    with pytest.raises(RelojInconsistente, match="no retrocede"):
        reloj.avanzar(-1)
    assert reloj.uptime_ms == 10_000


def test_sin_desvio_las_dos_horas_coinciden() -> None:
    reloj = reloj_de()
    reloj.avanzar(3_600_000)
    assert reloj.ahora() == reloj.ahora_de_verdad()
    assert reloj.ahora() == datetime(2026, 12, 3, 7, 0, 0, tzinfo=UTC)


def test_la_hora_del_equipo_lleva_zona() -> None:
    """El contrato exige `AwareDatetime`: un sobre con hora ingenua no es un evento."""
    assert reloj_de().ahora().tzinfo is not None


def test_un_reloj_adelantado_se_cree_en_el_futuro() -> None:
    reloj = reloj_de(desvio_ms=90_000)
    reloj.avanzar(1_000)
    assert reloj.ahora() - reloj.ahora_de_verdad() == timedelta(seconds=90)


def test_la_hora_de_pared_si_retrocede() -> None:
    """Alguien le cambia la hora a mano, o el NTP corrige de golpe. El equipo lo aguanta."""
    reloj = reloj_de()
    reloj.avanzar(600_000)
    antes = reloj.ahora()
    reloj.desajustar(-300_000)
    assert reloj.ahora() == antes - timedelta(minutes=5)
    assert reloj.uptime_ms == 600_000


def test_los_desajustes_se_acumulan() -> None:
    reloj = reloj_de(desvio_ms=1_000)
    reloj.desajustar(2_000)
    reloj.desajustar(-500)
    assert reloj.desvio_total_ms == 2_500


def test_la_deriva_crece_con_el_uptime() -> None:
    """50 ppm es un cuarzo malo de verdad: 180 ms cada hora."""
    reloj = reloj_de(deriva_ppm=50.0)
    assert reloj.desvio_total_ms == 0
    reloj.avanzar(3_600_000)
    assert reloj.desvio_total_ms == 180
    reloj.avanzar(3_600_000)
    assert reloj.desvio_total_ms == 360


def test_la_deriva_puede_ser_hacia_atras() -> None:
    reloj = reloj_de(deriva_ppm=-50.0)
    reloj.avanzar(3_600_000)
    assert reloj.desvio_total_ms == -180
    assert reloj.ahora() < reloj.ahora_de_verdad()


def test_la_deriva_se_suma_al_desvio_fijo() -> None:
    reloj = reloj_de(desvio_ms=1_000, deriva_ppm=50.0)
    reloj.avanzar(3_600_000)
    assert reloj.desvio_total_ms == 1_180
    assert reloj.ahora() == reloj.ahora_de_verdad() + timedelta(milliseconds=1_180)


def test_la_deriva_no_toca_el_monotono() -> None:
    """El desvío es del reloj de pared. `uptime_ms` es lo que ordena, y no se contamina."""
    reloj = reloj_de(desvio_ms=-86_400_000, deriva_ppm=200.0)
    reloj.avanzar(5_000)
    assert reloj.uptime_ms == 5_000


def test_el_arranque_por_omision_no_depende_de_hoy() -> None:
    """Una corrida del simulador se puede volver a correr y da los mismos sobres."""
    uno, otro = reloj_de(), reloj_de()
    for ms in (1_000, 250, 90_000):
        uno.avanzar(ms)
        otro.avanzar(ms)
    assert uno.ahora() == otro.ahora() == datetime(2026, 12, 3, 6, 1, 31, 250_000, tzinfo=UTC)


def test_el_arranque_se_puede_fijar() -> None:
    reloj = reloj_de(datetime(2020, 1, 1, tzinfo=UTC))
    assert reloj.ahora_de_verdad() == datetime(2020, 1, 1, tzinfo=UTC)


def test_un_equipo_que_arranca_en_1970_sigue_siendo_un_reloj() -> None:
    """La batería del RTC se descargó. El servidor tiene que poder recibir eso."""
    reloj = Reloj(arranque=datetime(2026, 12, 3, 6, 0, tzinfo=UTC), desvio_ms=-1_785_000_000_000)
    reloj.avanzar(1_000)
    assert reloj.ahora().year == 1970
    assert reloj.ahora_de_verdad().year == 2026
