"""Armar un sobre: lo que sale de acá o es un evento del contrato o es una excepción."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from swq_contracts import (
    ContributingSignal,
    DrowsinessDetected,
    DrowsinessLevel,
    Event,
    EventPayload,
    Family,
    Heartbeat,
    MonitoringQuality,
    MonitoringState,
    Severity,
    TripStart,
    timestamp_ms,
)
from swq_simulator import SEVERIDAD_POR_TIPO, armar, severidad_de, tipos_del_contrato

EQUIPO = "dev_0123456789abcdef"
INICIO = datetime(2026, 12, 3, 6, 0, 0, tzinfo=UTC)

LATIDO = Heartbeat(
    uptime_s=0, storage_free_mb=512, pending_events=0, monitoring_state=MonitoringState.ACTIVE
)
SOMNOLENCIA = DrowsinessDetected(
    confidence=0.8,
    monitoring_quality=MonitoringQuality.GOOD,
    level=DrowsinessLevel.MODERATE,
    contributing_signals=(ContributingSignal.PERCLOS,),
)


def _armar(payload: EventPayload = LATIDO, **extra: Any) -> Event:
    campos: dict[str, Any] = {
        "device_id": EQUIPO,
        "seq": 0,
        "uptime_ms": 0,
        "occurred_at": INICIO,
        "detector_version": "0.1.0",
        "thresholds_version": "0.1.0",
    }
    return armar(payload, **(campos | extra))


def test_la_tabla_de_severidades_cubre_todo_el_contrato() -> None:
    """Un tipo nuevo decide su severidad, no la hereda de un `.get(kind, INFO)`."""
    assert set(SEVERIDAD_POR_TIPO) == tipos_del_contrato()


def test_la_severidad_sale_de_la_tabla() -> None:
    assert severidad_de(LATIDO) is Severity.INFO
    assert severidad_de(SOMNOLENCIA) is Severity.CRITICAL


def test_el_que_emite_puede_pasar_la_severidad() -> None:
    """Una somnolencia leve no pita igual que una severa: la tabla es el punto de partida."""
    evento = _armar(SOMNOLENCIA, severity=Severity.WARNING)
    assert evento.severity is Severity.WARNING


def test_la_familia_sale_del_payload_y_no_se_escribe_a_mano() -> None:
    """El bug clásico del equipo: un sobre que declara una familia que no es la del tipo."""
    assert _armar(SOMNOLENCIA).family is Family.DROWSINESS
    assert _armar(LATIDO).family is Family.HEALTH


def test_el_identificador_lleva_la_hora_que_el_equipo_cree_que_es() -> None:
    """Si el reloj está desviado, el UUIDv7 queda desviado: es el dato, no el descuido."""
    desviado = INICIO + timedelta(hours=3)
    evento = _armar(occurred_at=desviado)
    assert evento.event_id.version == 7
    assert timestamp_ms(evento.event_id) == int(desviado.timestamp() * 1_000)


def test_dos_eventos_seguidos_no_comparten_identificador() -> None:
    assert _armar().event_id != _armar().event_id


def test_un_viaje_sin_turno_no_se_arma() -> None:
    """El sobre a medias no existe: el contrato valida acá, no en la ingesta."""
    with pytest.raises(ValidationError, match="no existe fuera de un turno"):
        _armar(TripStart(), trip_id=uuid4())
