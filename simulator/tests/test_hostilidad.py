"""Los modos hostiles del ADR 012: cada falla que ya se sabe que va a pasar, provocada."""

import json

import pytest
from banco import CIERRE, EQUIPO, cierre
from pydantic import ValidationError

from swq_contracts import MonitoringState, UnknownEvent, parse
from swq_simulator import (
    Equipo,
    Hostilidad,
    Outbox,
    RedHostil,
    ServidorEnMemoria,
    como_tipo_desconocido,
    reloj_de,
)


def _con_red(
    hostilidad: Hostilidad, capacidad: int = 10_000
) -> tuple[Equipo, ServidorEnMemoria, RedHostil]:
    servidor = ServidorEnMemoria()
    red = RedHostil(servidor, hostilidad)
    return Equipo(red, reloj=reloj_de(), outbox=Outbox(capacidad=capacidad)), servidor, red


def _emitir(equipo: Equipo, cuantos: int) -> None:
    for _ in range(cuantos):
        equipo.avanzar(1_000)
        equipo.emitir(CIERRE)


# --------------------------------------------------------------------------- la red


def test_sin_senal_no_llega_nada_y_tampoco_se_pierde_nada() -> None:
    equipo, servidor, red = _con_red(Hostilidad(perdida=1.0))
    _emitir(equipo, 5)
    equipo.drenar(intentos=3)
    assert len(servidor) == 0
    assert len(equipo.outbox) == 5
    assert red.perdidos == 3


def test_la_respuesta_cortada_duplica_los_sobres_y_no_los_datos() -> None:
    """El caso que obliga a deduplicar: el servidor guardó y el equipo nunca se enteró."""
    equipo, servidor, red = _con_red(Hostilidad(corte=1.0))
    _emitir(equipo, 3)
    assert equipo.enviar() == 0
    assert len(servidor) == 3
    assert len(equipo.outbox) == 3

    red.hostilidad = Hostilidad()
    equipo.drenar()
    assert len(equipo.outbox) == 0
    assert len(servidor) == 3
    assert servidor.duplicados == 3
    assert servidor.entregas == 6


def test_un_lote_aceptado_a_medias_devuelve_el_resto() -> None:
    """Confirmar por id y no con un "ok" es lo que permite que esto no pierda ni duplique."""
    equipo, servidor, _ = _con_red(Hostilidad(parcial=1.0))
    _emitir(equipo, 10)
    equipo.drenar()
    assert len(servidor) == 10
    assert servidor.duplicados == 0
    assert len(equipo.outbox) == 0


def test_el_lote_desordenado_no_cambia_la_historia() -> None:
    """`seq` existe para que el orden de llegada no sea la historia que se reconstruye."""
    equipo, servidor, _ = _con_red(Hostilidad(desorden=True))
    _emitir(equipo, 10)
    equipo.drenar()
    assert [evento.seq for evento in servidor.eventos] == list(range(10))
    assert servidor.huecos() == {}


def test_la_misma_semilla_da_la_misma_corrida() -> None:
    """Una prueba de red con azar global es una que un día falla sola y nadie sabe por qué."""
    hostil = Hostilidad(perdida=0.5, corte=0.2, parcial=0.3)
    corridas = []
    for _ in range(2):
        servidor = ServidorEnMemoria()
        equipo = Equipo(RedHostil(servidor, hostil), reloj=reloj_de())
        _emitir(equipo, 40)
        equipo.drenar()
        corridas.append((len(servidor), servidor.entregas, servidor.duplicados))
    assert corridas[0] == corridas[1]


def test_la_red_hostil_entrega_todo_cuando_se_la_deja_reintentar() -> None:
    """Hostil no es imposible: con reintentos, una red mala entrega lo mismo que una buena."""
    equipo, servidor, _ = _con_red(Hostilidad(perdida=0.5, corte=0.2, parcial=0.3, desorden=True))
    _emitir(equipo, 40)
    equipo.drenar(intentos=100)
    assert len(servidor) == 40
    assert servidor.huecos() == {}


# ------------------------------------------------------------------ tipos del futuro


def test_un_tipo_que_este_servidor_no_conoce_se_guarda_crudo() -> None:
    """Un equipo con firmware más nuevo. Descartarlo perdería la evidencia de un siniestro."""
    desconocido = parse(como_tipo_desconocido(cierre(7)))
    assert isinstance(desconocido, UnknownEvent)
    assert desconocido.kind == "driver_sneezed"
    assert desconocido.device_id == EQUIPO
    assert desconocido.payload()["seq"] == 7


def test_un_tipo_conocido_con_datos_invalidos_si_se_rechaza() -> None:
    """La distinción fina del contrato: tolerar lo desconocido no es dejar de validar."""
    crudo = json.loads(como_tipo_desconocido(cierre(0), kind="prolonged_eye_closure"))
    crudo["payload"]["closure_ms"] = 10
    with pytest.raises(ValidationError):
        parse(json.dumps(crudo))


# --------------------------------------------------------- el turno entero sin señal


def test_un_turno_sin_senal_pierde_telemetria_y_deja_el_hueco_explicado() -> None:
    """El ADR 020 de punta a punta, que es lo que el simulador existe para poder probar.

    Ocho horas sin red con una cola chica: se pierden latidos, no se pierde ni una detección,
    y cuando vuelve la señal el servidor recibe el `device_fault` que explica el hueco. Un
    hueco acompañado de un `storage_full` es un descarte declarado; uno solo es otra falla.
    """
    equipo, servidor, red = _con_red(Hostilidad(perdida=1.0), capacidad=20)
    equipo.abrir_turno("E-42")
    for minuto in range(120):
        equipo.avanzar(60_000)
        equipo.latir()
        if minuto % 20 == 19:
            equipo.emitir(CIERRE)
        equipo.enviar()

    detecciones_emitidas = sum(
        1 for evento in equipo.outbox if evento.kind == "prolonged_eye_closure"
    )
    assert detecciones_emitidas == 6
    assert set(equipo.outbox.descartados) == {"heartbeat"}

    red.hostilidad = Hostilidad()
    equipo.drenar(intentos=50)
    assert len(equipo.outbox) == 0
    assert len(servidor.de_tipo("prolonged_eye_closure")) == 6
    assert len(servidor.descartes_declarados()) == 1
    assert servidor.huecos()[EQUIPO]
    assert servidor.eventos[0].payload.model_dump()["kind"] == "shift_start"


def test_la_cobertura_no_se_infla_porque_se_pierdan_latidos() -> None:
    """Las transiciones de monitoreo son irrenunciables justamente por esto (ADR 016)."""
    equipo, servidor, red = _con_red(Hostilidad(perdida=1.0), capacidad=10)
    equipo.cambiar_monitoreo(MonitoringState.CAMERA_BLOCKED)
    for _ in range(50):
        equipo.avanzar(60_000)
        equipo.latir()
        equipo.enviar()
    equipo.avanzar(60_000)
    equipo.cambiar_monitoreo(MonitoringState.ACTIVE)

    red.hostilidad = Hostilidad()
    equipo.drenar(intentos=50)
    transiciones = servidor.de_tipo("monitoring_state_changed")
    assert [evento.payload.model_dump()["to_state"] for evento in transiciones] == [
        MonitoringState.CAMERA_BLOCKED,
        MonitoringState.ACTIVE,
    ]
