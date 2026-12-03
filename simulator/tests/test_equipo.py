"""El equipo completo: secuencia, turno, viaje, monitoreo, descarte y reintento."""

import pytest
from banco import CIERRE, banco

from swq_contracts import (
    DeviceFault,
    Heartbeat,
    MonitoringChangeReason,
    MonitoringState,
    ShiftEnd,
    ShiftEndReason,
    ShiftStart,
    TripEnd,
)
from swq_simulator import (
    ESPERA_MAXIMA_MS,
    Equipo,
    EquipoInconsistente,
    Hostilidad,
    ServidorEnMemoria,
    reloj_de,
)

TODO = Hostilidad(perdida=1.0)
"""Sin red: el turno entero en una zona sin señal."""


# ------------------------------------------------------------------------- la secuencia


def test_la_secuencia_arranca_en_cero_y_no_salta() -> None:
    equipo, _ = banco()
    equipo.abrir_turno("E-42")
    for _ in range(5):
        equipo.avanzar(1_000)
        equipo.emitir(CIERRE)
    assert [evento.seq for evento in equipo.outbox] == [0, 1, 2, 3, 4, 5]


def test_la_secuencia_no_retrocede_porque_un_envio_falle() -> None:
    equipo, _ = banco(TODO)
    equipo.emitir(CIERRE)
    equipo.enviar()
    equipo.avanzar(2_000)
    assert equipo.emitir(CIERRE).seq == 1


def test_el_sobre_lleva_las_dos_versiones() -> None:
    """Sin `thresholds_version` el histórico deja de ser comparable entre semanas."""
    equipo, _ = banco(detector_version="1.2.3", thresholds_version="0.9.0")
    evento = equipo.emitir(CIERRE)
    assert (evento.detector_version, evento.thresholds_version) == ("1.2.3", "0.9.0")


# ------------------------------------------------------------------------ turno y viaje


def test_el_turno_ancla_a_todo_lo_que_pasa_dentro() -> None:
    equipo, _ = banco()
    inicio = equipo.abrir_turno("E-42")
    dentro = equipo.emitir(CIERRE)
    assert isinstance(inicio.payload, ShiftStart)
    assert inicio.payload.driver_ref == "E-42"
    assert inicio.shift_id == dentro.shift_id == equipo.shift_id


def test_cerrado_el_turno_no_hay_a_quien_atribuirle_nada() -> None:
    equipo, _ = banco()
    equipo.abrir_turno("E-42")
    equipo.avanzar(3_600_000)
    fin = equipo.cerrar_turno()
    assert isinstance(fin.payload, ShiftEnd)
    assert fin.payload.duration_s == 3_600
    assert fin.payload.reason is ShiftEndReason.DRIVER_ACTION
    assert equipo.emitir(CIERRE).shift_id is None


def test_un_conductor_no_releva_a_otro_sin_cerrar() -> None:
    equipo, _ = banco()
    equipo.abrir_turno("E-42")
    with pytest.raises(EquipoInconsistente, match="ya hay un turno abierto"):
        equipo.abrir_turno("E-43")


def test_no_se_cierra_un_turno_que_no_existe() -> None:
    equipo, _ = banco()
    with pytest.raises(EquipoInconsistente, match="no hay turno"):
        equipo.cerrar_turno()


def test_un_viaje_no_existe_fuera_de_un_turno() -> None:
    equipo, _ = banco()
    with pytest.raises(EquipoInconsistente, match="fuera de un turno"):
        equipo.arrancar_viaje()


def test_un_viaje_no_sobrevive_a_su_turno() -> None:
    equipo, _ = banco()
    equipo.abrir_turno("E-42")
    equipo.arrancar_viaje()
    with pytest.raises(EquipoInconsistente, match="viaje abierto"):
        equipo.cerrar_turno()


def test_el_viaje_ancla_sus_eventos() -> None:
    equipo, _ = banco()
    equipo.abrir_turno("E-42")
    equipo.arrancar_viaje(odometer_km=1_000.0)
    dentro = equipo.emitir(CIERRE)
    assert dentro.trip_id == equipo.trip_id
    equipo.avanzar(60_000)
    equipo.terminar_viaje(distance_km=20.0)
    assert equipo.emitir(CIERRE).trip_id is None


def test_los_kilometros_monitoreados_salen_del_tiempo_monitoreado() -> None:
    """Tapar la cámara la mitad del viaje reporta la mitad de los kilómetros monitoreados.

    Es lo que impide el incentivo perverso del ADR 016: con el denominador en los kilómetros
    totales, el vehículo con la cámara tapada sería el que mejor número muestra.
    """
    equipo, _ = banco()
    equipo.abrir_turno("E-42")
    equipo.arrancar_viaje()
    equipo.avanzar(60_000)
    equipo.cambiar_monitoreo(MonitoringState.CAMERA_BLOCKED)
    equipo.avanzar(60_000)
    fin = equipo.terminar_viaje(distance_km=100.0)
    assert isinstance(fin.payload, TripEnd)
    assert fin.payload.monitored_distance_km == 50.0
    assert fin.payload.duration_s == 120


def test_el_que_sabe_la_distancia_monitoreada_la_pasa() -> None:
    equipo, _ = banco()
    equipo.abrir_turno("E-42")
    equipo.arrancar_viaje()
    equipo.avanzar(60_000)
    fin = equipo.terminar_viaje(distance_km=100.0, monitored_distance_km=12.5)
    assert isinstance(fin.payload, TripEnd)
    assert fin.payload.monitored_distance_km == 12.5


# --------------------------------------------------------------------------- monitoreo


def test_la_transicion_lleva_cuanto_duro_el_estado_anterior() -> None:
    equipo, _ = banco()
    equipo.avanzar(45_000)
    cambio = equipo.cambiar_monitoreo(MonitoringState.NO_FACE)
    assert cambio.payload.model_dump() == {
        "kind": "monitoring_state_changed",
        "from_state": MonitoringState.ACTIVE,
        "to_state": MonitoringState.NO_FACE,
        "reason": MonitoringChangeReason.DRIVER_ABSENT,
        "previous_state_duration_ms": 45_000,
    }
    assert equipo.estado is MonitoringState.NO_FACE


def test_volver_a_active_es_recuperarse() -> None:
    """El contrato ata `reason=recovered` a `to_state=active`: la tabla no puede fallar."""
    equipo, _ = banco()
    equipo.cambiar_monitoreo(MonitoringState.LOW_LIGHT)
    equipo.avanzar(10_000)
    vuelta = equipo.cambiar_monitoreo(MonitoringState.ACTIVE)
    assert vuelta.payload.model_dump()["reason"] is MonitoringChangeReason.RECOVERED


def test_el_latido_cuenta_lo_que_hay_antes_de_el() -> None:
    equipo, _ = banco()
    equipo.emitir(CIERRE)
    equipo.emitir(CIERRE)
    equipo.avanzar(90_000)
    latido = equipo.latir()
    assert isinstance(latido.payload, Heartbeat)
    assert latido.payload.pending_events == 2
    assert latido.payload.uptime_s == 90
    assert latido.payload.monitoring_state is MonitoringState.ACTIVE


# ----------------------------------------------------------------- el outbox que se llena


def test_el_primer_descarte_se_declara() -> None:
    """El outbox no puede armar el aviso: necesita reloj y secuencia, que son del equipo."""
    equipo, _ = banco(capacidad=2)
    equipo.latir()
    equipo.latir()
    equipo.emitir(CIERRE)
    avisos = [evento for evento in equipo.outbox if evento.kind == "device_fault"]
    assert len(avisos) == 1
    assert avisos[0].payload.model_dump()["fault"] is DeviceFault.STORAGE_FULL
    assert "heartbeat=1" in avisos[0].payload.model_dump()["detail"]


def test_el_aviso_no_se_repite_en_cada_descarte() -> None:
    """Llenar la cola de avisos de que la cola está llena sería la peor forma de avisar."""
    equipo, _ = banco(capacidad=3)
    for _ in range(20):
        equipo.avanzar(1_000)
        equipo.latir()
        equipo.emitir(CIERRE)
    assert [evento.kind for evento in equipo.outbox].count("device_fault") <= 1
    assert equipo.outbox.total_descartado > 0


def test_el_aviso_vuelve_despues_de_vaciarse() -> None:
    """Un segundo episodio de llenado es un hecho nuevo y se cuenta como tal."""
    equipo, servidor = banco(capacidad=2)
    equipo.latir()
    equipo.latir()
    equipo.emitir(CIERRE)
    equipo.drenar()
    assert len(equipo.outbox) == 0
    equipo.latir()
    equipo.latir()
    equipo.emitir(CIERRE)
    equipo.drenar()
    assert len(servidor.descartes_declarados()) == 2


# ------------------------------------------------------------------------- la entrega


def test_lo_que_el_servidor_confirma_se_borra() -> None:
    equipo, servidor = banco()
    equipo.abrir_turno("E-42")
    equipo.emitir(CIERRE)
    assert equipo.enviar() == 2
    assert len(equipo.outbox) == 0
    assert len(servidor) == 2


def test_lo_que_no_se_pudo_enviar_sigue_estando() -> None:
    equipo, servidor = banco(TODO)
    equipo.emitir(CIERRE)
    assert equipo.enviar() == 0
    assert len(equipo.outbox) == 1
    assert len(servidor) == 0


def test_la_espera_crece_y_se_topa() -> None:
    """Reintentar cada segundo durante ocho horas gasta la batería que hace falta para pitar."""
    equipo, _ = banco(TODO)
    equipo.emitir(CIERRE)
    esperas = []
    for _ in range(10):
        equipo.avanzar(equipo.espera_ms)
        equipo.enviar()
        esperas.append(equipo.espera_ms)
    assert esperas[:4] == [1_000, 2_000, 4_000, 8_000]
    assert esperas[-1] == ESPERA_MAXIMA_MS


def test_durante_la_espera_el_equipo_no_insiste() -> None:
    equipo, servidor = banco(TODO)
    equipo.emitir(CIERRE)
    equipo.enviar()
    assert not equipo.puede_enviar
    assert equipo.enviar() == 0
    assert servidor.entregas == 0


def test_cuando_vuelve_la_senal_entra_todo() -> None:
    equipo, servidor = banco()
    equipo.abrir_turno("E-42")
    for _ in range(120):
        equipo.avanzar(1_000)
        equipo.emitir(CIERRE)
    assert equipo.drenar() == 121
    assert len(equipo.outbox) == 0
    assert len(servidor) == 121
    assert servidor.huecos() == {}


# ------------------------------------------------------------------------ el reloj malo


def test_un_reloj_desviado_ensucia_la_hora_y_no_el_orden() -> None:
    """La hora de pared miente; `seq` y `uptime_ms` no. Es la garantía que queda en pie."""
    equipo, servidor = banco()
    equipo.reloj.desajustar(3_600_000)
    primero = equipo.emitir(CIERRE)
    equipo.reloj.desajustar(-7_200_000)
    equipo.avanzar(1_000)
    segundo = equipo.emitir(CIERRE)
    assert segundo.occurred_at < primero.occurred_at
    assert segundo.uptime_ms > primero.uptime_ms
    assert segundo.seq > primero.seq
    equipo.drenar()
    assert [evento.seq for evento in servidor.eventos] == [0, 1]


def test_el_equipo_usa_el_reloj_que_le_dieron() -> None:
    equipo = Equipo(ServidorEnMemoria(), reloj=reloj_de(desvio_ms=90_000, deriva_ppm=50.0))
    equipo.avanzar(3_600_000)
    evento = equipo.emitir(CIERRE)
    assert (evento.occurred_at - equipo.reloj.ahora_de_verdad()).total_seconds() == 90.18


# ---------------------------------------------------------------------------- guiones


def test_un_guion_se_reproduce_y_se_entrega_en_el_camino() -> None:
    equipo, servidor = banco()
    equipo.correr([(1_000, CIERRE)] * 10, enviar_cada_ms=5_000)
    assert equipo.reloj.uptime_ms == 10_000
    assert len(servidor) == 10 - len(equipo.outbox)
    equipo.drenar()
    assert len(servidor) == 10
