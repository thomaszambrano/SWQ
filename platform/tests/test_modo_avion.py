"""El turno sin señal: el simulador contra la ingesta real, por un socket y a Postgres.

Es la prueba que ninguna de las otras podía hacer. `test_ingesta.py` ejerce el servidor con
un `TestClient` y lotes escritos a mano; las noventa y tres del simulador ejercen el equipo
contra un servidor en memoria. Ninguna de las dos prueba lo único que importa el primer día
en un camión: **que un turno entero sin señal no pierda una detección.**

Acá corren las dos mitades de verdad, y nada en el medio es un doble:

    Equipo (simulador) → urllib → uvicorn → FastAPI → SQLAlchemy → Postgres

El guion es dos horas de turno con la señal caída, con la cola más chica que lo que el turno
produce, así que el equipo tiene que **elegir qué pierde** (ADR 020). Después vuelve la
señal, drena, y lo que se verifica en la base es lo que el ADR promete:

1. **Ninguna detección se perdió.** Es el producto; si esto falla, el sistema no sirve.
2. **Lo que se perdió fueron latidos**, que son reconstruibles con el siguiente.
3. **El hueco en `seq` está explicado** por un `device_fault` con `fault=storage_full`. Un
   hueco explicado es un descarte declarado y se investiga distinto de una pérdida.
4. El turno quedó abierto y cerrado, y la salud del equipo quedó al día.

La dependencia va en una sola dirección (ADR 021): esta prueba vive en `platform/` porque
necesita Postgres, e importa `swq_simulator`. El simulador no importa `swq_platform` ni
sabe que existe.
"""

from __future__ import annotations

import socket
import time
from collections.abc import Iterator
from contextlib import contextmanager
from threading import Thread
from typing import Any

import pytest
import uvicorn
from sqlalchemy import Engine

from swq_contracts import (
    DeviceFault,
    DeviceFaultReported,
    Event,
    Eye,
    IdentificationMethod,
    MonitoringQuality,
    ProlongedEyeClosure,
    ShiftEndReason,
)
from swq_platform.ingest_api import crear
from swq_platform.ingest_api.identidad import enrolar
from swq_platform.shared.configuracion import para_pruebas
from swq_simulator import (
    EnvioFallido,
    Equipo,
    Outbox,
    Recibo,
    Transporte,
    TransporteHTTP,
    reloj_de,
)

from .filas import EQUIPO, equipo
from .test_ingesta import filas_de, uno

CONDUCTOR = "CC-80210"
CAPACIDAD = 40
"""La cola del equipo, chica a propósito: el guion produce más de esto, así que el descarte
ocurre de verdad. Con la cola real (10.000) este turno entraría entero y la prueba no
probaría la política, sólo el camino feliz."""

TOPE_DE_EVENTOS = 50


# ----------------------------------------------------------------- el servidor de verdad


def _puerto_libre() -> int:
    with socket.socket() as sonda:
        sonda.bind(("127.0.0.1", 0))
        return int(sonda.getsockname()[1])


@contextmanager
def servir(app: Any) -> Iterator[str]:
    """La app en un `uvicorn` en un hilo. Devuelve su URL y la apaga al salir.

    Es `uvicorn` y no `TestClient` porque el equipo habla por `urllib`: el `TestClient` no
    abre puerto, y lo que acá se quiere probar incluye la serialización, las cabeceras y los
    códigos de estado tal como viajan.
    """
    puerto = _puerto_libre()
    servidor = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=puerto, log_level="warning")
    )
    hilo = Thread(target=servidor.run, daemon=True)
    hilo.start()
    try:
        _esperar(servidor, hilo)
        yield f"http://127.0.0.1:{puerto}"
    finally:
        servidor.should_exit = True
        hilo.join(timeout=10)


def _esperar(servidor: uvicorn.Server, hilo: Thread, limite_s: float = 15.0) -> None:
    """Espera a que `uvicorn` diga que arrancó. Un `sleep` fijo es o lento o frágil.

    Se pregunta por `started` y no se golpea el puerto porque un `connect` a un puerto
    cerrado del propio equipo falla en microsegundos: un lazo de intentos sin pausa se gasta
    todos antes de que el servidor alcance a abrir.
    """
    limite = time.monotonic() + limite_s
    while time.monotonic() < limite:
        if servidor.started:
            return
        if not hilo.is_alive():
            raise AssertionError("el servidor se murió al arrancar")
        time.sleep(0.02)
    raise AssertionError("el servidor no arrancó")


class Interruptor:
    """Un transporte que envuelve al real y le corta la señal cuando se le dice.

    Determinista y no probabilístico: lo que se prueba es un turno **entero** sin señal, y
    con una probabilidad por envío la prueba diría cosas distintas según la semilla.
    """

    def __init__(self, destino: Transporte) -> None:
        self.destino = destino
        self.caido = False
        self.intentos_en_el_tunel = 0

    def enviar(self, lote: tuple[Event, ...]) -> Recibo:
        if self.caido:
            self.intentos_en_el_tunel += 1
            raise EnvioFallido("sin señal: el camión va por el túnel")
        return self.destino.enviar(lote)


# ------------------------------------------------------------------------------ el guion


CIERRES = 20
"""Un cierre de ojos cada seis minutos de las dos horas. Son más que en un turno sano a
propósito: tienen que ser más de los que caben en la cola para que la prueba diga algo."""


def _correr_el_turno(aparato: Equipo) -> None:
    """Dos horas: abre turno, arranca viaje, late cada minuto, cierra los ojos cada seis.

    Se maneja con los métodos del equipo —`abrir_turno`, `arrancar_viaje`— y no emitiendo los
    payloads sueltos, porque es el equipo el que acuña el `shift_id` y el `trip_id` que todos
    los eventos del turno llevan. Un `ShiftStart` emitido a mano viaja sin `shift_id`, el
    servidor no tiene turno que abrir, y la atribución del ADR 014 se queda sin ancla.
    """
    aparato.abrir_turno(CONDUCTOR, IdentificationMethod.NFC_CARD)
    aparato.avanzar(1_000)
    aparato.arrancar_viaje(odometer_km=120_000.0)
    for minuto in range(120):
        aparato.avanzar(60_000)
        aparato.latir()
        if minuto % 6 == 5:
            aparato.avanzar(500)
            aparato.emitir(
                ProlongedEyeClosure(
                    confidence=0.9,
                    monitoring_quality=MonitoringQuality.GOOD,
                    closure_ms=1_200 + minuto,
                    eye=Eye.BOTH,
                )
            )
        aparato.enviar()
    aparato.avanzar(1_000)
    aparato.terminar_viaje(distance_km=90.0, odometer_km=120_090.0)
    aparato.cerrar_turno(ShiftEndReason.DRIVER_ACTION)


# ------------------------------------------------------------------------------ la prueba


@pytest.fixture
def credencial(motor: Engine) -> str:
    """El equipo aprovisionado y su secreto, como lo haría el operador en la instalación."""
    with motor.begin() as conexion:
        equipo(conexion)
        return enrolar(conexion, EQUIPO)


def test_un_turno_entero_sin_senal_no_pierde_una_deteccion(motor: Engine, credencial: str) -> None:
    app = crear(
        config=para_pruebas(servicio="ingest-api", maximo_de_eventos_por_lote=TOPE_DE_EVENTOS),
        motor=motor,
    )
    with servir(app) as url:
        red = Interruptor(TransporteHTTP(url, EQUIPO, credencial, tiempo_limite_s=5.0))
        aparato = Equipo(
            red,
            reloj=reloj_de(),
            outbox=Outbox(capacidad=CAPACIDAD),
            tamano_lote=TOPE_DE_EVENTOS,
        )

        red.caido = True
        _correr_el_turno(aparato)
        assert red.intentos_en_el_tunel > 0, "el guion no intentó enviar: no probó nada"
        assert aparato.outbox.total_descartado > 0, (
            "la cola no se llenó: subí el guion o bajá la cola"
        )

        red.caido = False
        entregados = aparato.drenar(intentos=200)

    assert entregados > 0
    assert len(aparato.outbox) == 0, "volvió la señal y la cola no se vació"
    assert aparato.outbox.rechazados.total() == 0, "el servidor rechazó algo que armó el equipo"

    # 1. Ninguna detección se perdió. Es la razón de ser del ADR 020.
    descartadas = aparato.outbox.descartados["prolonged_eye_closure"]
    assert descartadas == 0
    cierres = uno(motor, "select count(*) from events where kind = 'prolonged_eye_closure'")
    assert cierres == CIERRES

    # 2. Lo que se perdió fueron latidos: el siguiente dice lo mismo.
    assert set(aparato.outbox.descartados) == {"heartbeat"}

    # 3. El hueco en `seq` está explicado por un `device_fault` del propio equipo.
    guardadas = {s for (s,) in filas_de(motor, "select seq from events order by seq")}
    huecos = set(range(aparato.seq)) - guardadas
    assert huecos, "no hubo hueco: el descarte no llegó a la base"
    assert len(huecos) == aparato.outbox.total_descartado
    fallas = filas_de(
        motor,
        "select payload->>'fault' from events where kind = 'device_fault' order by seq",
    )
    assert [f for (f,) in fallas] == ["storage_full"]

    # 4. El turno abrió con su conductor y cerró, y la salud quedó al día.
    turno = filas_de(motor, "select driver_ref, ended_at, end_reason from shifts")
    assert len(turno) == 1
    assert turno[0].driver_ref == CONDUCTOR
    assert turno[0].ended_at is not None
    assert turno[0].end_reason == "driver_action"
    assert uno(motor, "select count(*) from device_health where device_id = :d", d=EQUIPO) == 1

    # Y la ingesta anunció cada evento una sola vez, que es lo que el worker va a leer.
    anuncios = uno(motor, "select count(*) from outbox where topic = 'event_ingested'")
    assert anuncios == uno(motor, "select count(*) from events")


def test_el_equipo_pide_un_solo_token_para_todo_el_turno(motor: Engine, credencial: str) -> None:
    """Una hora de token y un turno de dos: el equipo no cambia credencial por lote.

    Lo que se vigila es que no se vuelva a pedir por cada envío. Pedir uno por lote
    funcionaría —y le costaría un scrypt al servidor por cada lote de cada camión.
    """
    app = crear(
        config=para_pruebas(servicio="ingest-api", maximo_de_eventos_por_lote=TOPE_DE_EVENTOS),
        motor=motor,
    )
    with servir(app) as url:
        transporte = TransporteHTTP(url, EQUIPO, credencial, tiempo_limite_s=5.0)
        aparato = Equipo(transporte, reloj=reloj_de(), outbox=Outbox())
        for _ in range(5):
            aparato.emitir(
                DeviceFaultReported(
                    fault=DeviceFault.CAMERA, detail="lente sucio", recoverable=True
                )
            )
            aparato.avanzar(1_000)
            aparato.enviar()

        assert transporte.tokens_pedidos == 1
        assert transporte.renovaciones_por_401 == 0
    assert uno(motor, "select count(*) from device_tokens") == 1
