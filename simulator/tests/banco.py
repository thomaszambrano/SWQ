"""Banco de pruebas del simulador: eventos y equipos armados en una línea.

No se llama `conftest` a propósito. Hay tres carpetas de pruebas en el repositorio y ninguna
es un paquete, así que todas terminan en `sys.path`: dos módulos con el mismo nombre se
tapan entre sí en silencio. `tests/test_estructura.py` lo prohíbe para los `test_*.py`, y el
mismo cuidado vale para los módulos de apoyo.
"""

from datetime import UTC, datetime, timedelta
from typing import Any

from swq_contracts import (
    ContributingSignal,
    DeviceFault,
    DeviceFaultReported,
    DrowsinessDetected,
    DrowsinessLevel,
    Event,
    EventPayload,
    Eye,
    Heartbeat,
    MonitoringQuality,
    MonitoringState,
    OdometerSample,
    OdometerSource,
    ProlongedEyeClosure,
    TripStart,
)
from swq_simulator import Equipo, Hostilidad, Outbox, RedHostil, ServidorEnMemoria, armar, reloj_de

EQUIPO = "dev_0123456789abcdef"
OTRO_EQUIPO = "dev_fedcba9876543210"
INICIO = datetime(2026, 12, 3, 6, 0, 0, tzinfo=UTC)
DETECTOR = "0.1.0"
UMBRALES = "0.1.0"


def evento(payload: EventPayload, seq: int = 0, device_id: str = EQUIPO) -> Event:
    """Un sobre legal con `seq` y hora coherentes, para probar lo que no es el equipo."""
    return armar(
        payload,
        device_id=device_id,
        seq=seq,
        uptime_ms=seq * 1_000,
        occurred_at=INICIO + timedelta(seconds=seq),
        detector_version=DETECTOR,
        thresholds_version=UMBRALES,
    )


def latido(seq: int = 0, device_id: str = EQUIPO) -> Event:
    return evento(
        Heartbeat(
            uptime_s=seq,
            storage_free_mb=512,
            pending_events=0,
            monitoring_state=MonitoringState.ACTIVE,
        ),
        seq,
        device_id,
    )


def odometro(seq: int = 0, device_id: str = EQUIPO) -> Event:
    return evento(
        OdometerSample(odometer_km=1_000.0 + seq, source=OdometerSource.GPS), seq, device_id
    )


def viaje(seq: int = 0, device_id: str = EQUIPO) -> Event:
    return evento(TripStart(odometer_km=1_000.0), seq, device_id)


def cierre(seq: int = 0, device_id: str = EQUIPO) -> Event:
    return evento(
        ProlongedEyeClosure(
            confidence=0.9,
            monitoring_quality=MonitoringQuality.GOOD,
            closure_ms=1_200,
            eye=Eye.BOTH,
        ),
        seq,
        device_id,
    )


def somnolencia(seq: int = 0, device_id: str = EQUIPO) -> Event:
    return evento(
        DrowsinessDetected(
            confidence=0.8,
            monitoring_quality=MonitoringQuality.GOOD,
            level=DrowsinessLevel.MODERATE,
            contributing_signals=(ContributingSignal.PERCLOS,),
        ),
        seq,
        device_id,
    )


def falla(seq: int = 0, fault: DeviceFault = DeviceFault.STORAGE_FULL) -> Event:
    return evento(DeviceFaultReported(fault=fault, detail="x", recoverable=True), seq)


CIERRE = ProlongedEyeClosure(
    confidence=0.9, monitoring_quality=MonitoringQuality.GOOD, closure_ms=1_200, eye=Eye.BOTH
)
"""El payload suelto, para los guiones del equipo, que pone el sobre por su cuenta."""


def banco(
    hostilidad: Hostilidad | None = None,
    *,
    capacidad: int = 10_000,
    semilla: int = 1,
    **extra: Any,
) -> tuple[Equipo, ServidorEnMemoria]:
    """Un equipo recién arrancado contra un servidor en memoria, con la red que se pida."""
    servidor = ServidorEnMemoria()
    transporte = RedHostil(servidor, hostilidad, semilla) if hostilidad else servidor
    equipo = Equipo(
        transporte,
        reloj=reloj_de(),
        outbox=Outbox(capacidad=capacidad),
        **extra,
    )
    return equipo, servidor
