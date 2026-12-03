"""La política del ADR 020: qué se pierde cuando la cola se llena, y qué no se pierde nunca.

Es el único lugar donde el caso se puede provocar antes de tener equipo: en el camión pasa
después de ocho horas sin señal, acá pasa con una capacidad de dos.
"""

import pytest
from banco import cierre, falla, latido, odometro, viaje

from swq_simulator import CLASE_POR_TIPO, Clase, Outbox, clase_de, tipos_del_contrato

# ------------------------------------------------------------------- la tabla de clases


def test_la_tabla_de_clases_cubre_todo_el_contrato() -> None:
    """Un tipo nuevo no entra al sistema sin que alguien decida qué pasa cuando sobra.

    Si esta prueba falla es porque el contrato creció: la respuesta no es agregar una clase
    por omisión, es decidir la clase del tipo nuevo en el ADR 020.
    """
    assert set(CLASE_POR_TIPO) == tipos_del_contrato()


def test_las_detecciones_son_irrenunciables() -> None:
    assert clase_de(cierre()) is Clase.IRRENUNCIABLE


def test_el_latido_y_el_odometro_son_descartables() -> None:
    assert clase_de(latido()) is Clase.DESCARTABLE
    assert clase_de(odometro()) is Clase.DESCARTABLE


def test_el_aviso_de_que_el_equipo_esta_en_problemas_es_irrenunciable() -> None:
    """Descartar el `storage_full` por falta de espacio dejaría el descarte en silencio."""
    assert clase_de(falla()) is Clase.IRRENUNCIABLE


def test_el_orden_de_las_clases_es_el_de_descarte() -> None:
    assert Clase.DESCARTABLE < Clase.NORMAL < Clase.IRRENUNCIABLE


# -------------------------------------------------------------------------- encolar


def test_un_outbox_de_cero_no_es_una_cola() -> None:
    with pytest.raises(ValueError, match="no es una cola"):
        Outbox(capacidad=0)


def test_mientras_haya_espacio_no_se_descarta_nada() -> None:
    outbox = Outbox(capacidad=3)
    assert outbox.encolar(latido(0)) == []
    assert outbox.encolar(cierre(1)) == []
    assert len(outbox) == 2
    assert not outbox.lleno
    assert outbox.total_descartado == 0


def test_la_cola_sale_en_orden_de_llegada() -> None:
    outbox = Outbox(capacidad=5)
    for evento in (cierre(0), latido(1), viaje(2)):
        outbox.encolar(evento)
    assert [evento.seq for evento in outbox] == [0, 1, 2]


def test_lleno_descarta_la_clase_mas_baja_aunque_sea_la_mas_nueva() -> None:
    """Un latido de hace un segundo se va antes que una detección de hace cuatro horas."""
    outbox = Outbox(capacidad=2)
    outbox.encolar(cierre(0))
    outbox.encolar(latido(1))
    descartados = outbox.encolar(cierre(2))
    assert [evento.seq for evento in descartados] == [1]
    assert [evento.seq for evento in outbox] == [0, 2]


def test_dentro_de_la_misma_clase_se_va_lo_mas_viejo() -> None:
    outbox = Outbox(capacidad=2)
    outbox.encolar(latido(0))
    outbox.encolar(latido(1))
    descartados = outbox.encolar(viaje(2))
    assert [evento.seq for evento in descartados] == [0]
    assert [evento.seq for evento in outbox] == [1, 2]


def test_lo_que_llega_se_descarta_a_si_mismo_si_es_lo_que_menos_vale() -> None:
    """Un viaje no tira una detección para entrar: el que no cabe es el viaje."""
    outbox = Outbox(capacidad=1)
    outbox.encolar(cierre(0))
    (descartado,) = outbox.encolar(viaje(1))
    assert descartado.kind == "trip_start"
    assert [evento.seq for evento in outbox] == [0]
    assert outbox.descartados == {"trip_start": 1}


def test_entre_dos_detecciones_gana_la_que_esta_pasando_ahora() -> None:
    """El ADR 020 rechazó la cola cerrada: descartar lo nuevo tira el microsueño de ahora."""
    outbox = Outbox(capacidad=1)
    outbox.encolar(cierre(0))
    (descartado,) = outbox.encolar(cierre(1))
    assert descartado.seq == 0
    assert [evento.seq for evento in outbox] == [1]


def test_un_irrenunciable_barre_todo_lo_barrible_hasta_entrar() -> None:
    outbox = Outbox(capacidad=3)
    outbox.encolar(latido(0))
    outbox.encolar(odometro(1))
    outbox.encolar(viaje(2))
    descartados = outbox.encolar(cierre(3))
    assert [evento.seq for evento in descartados] == [0]
    assert [evento.seq for evento in outbox] == [1, 2, 3]


def test_el_descarte_queda_contado_por_tipo() -> None:
    """El conteo es lo que viaja en el `detail` del `device_fault`: sin eso sería silencio."""
    outbox = Outbox(capacidad=2)
    outbox.encolar(latido(0))
    outbox.encolar(odometro(1))
    outbox.encolar(cierre(2))
    outbox.encolar(cierre(3))
    assert outbox.descartados == {"heartbeat": 1, "odometer_sample": 1}
    assert outbox.total_descartado == 2


def test_lo_que_se_descarta_se_devuelve_al_que_encola() -> None:
    """El outbox no puede armar el `device_fault` solo: necesita el reloj y la secuencia."""
    outbox = Outbox(capacidad=1)
    outbox.encolar(latido(0))
    (descartado,) = outbox.encolar(cierre(1))
    assert descartado.kind == "heartbeat"
    assert descartado.seq == 0


def test_un_turno_sin_red_pierde_telemetria_y_conserva_las_detecciones() -> None:
    """El caso que el ADR 020 existe para resolver, en pequeño."""
    outbox = Outbox(capacidad=10)
    seq = 0
    detecciones = 0
    for minuto in range(20):
        outbox.encolar(latido(seq))
        seq += 1
        if minuto % 4 == 3:
            outbox.encolar(cierre(seq))
            seq += 1
            detecciones += 1
    assert detecciones == 5
    assert [evento.kind for evento in outbox].count("prolonged_eye_closure") == 5
    assert set(outbox.descartados) == {"heartbeat"}


# ----------------------------------------------------------------- entrega al menos una vez


def test_un_lote_no_borra_nada() -> None:
    """Un outbox que borra al sacar convierte cada corte de red en pérdida."""
    outbox = Outbox(capacidad=5)
    for evento in (cierre(0), latido(1), viaje(2)):
        outbox.encolar(evento)
    lote = outbox.lote(2)
    assert [evento.seq for evento in lote] == [0, 1]
    assert len(outbox) == 3
    assert outbox.en_vuelo == 2
    assert [evento.seq for evento in outbox] == [2]


def test_un_lote_vacio_no_es_un_envio() -> None:
    with pytest.raises(ValueError, match="no es un envío"):
        Outbox().lote(0)


def test_un_lote_mas_grande_que_la_cola_saca_lo_que_hay() -> None:
    outbox = Outbox()
    outbox.encolar(cierre(0))
    assert len(outbox.lote(100)) == 1
    assert outbox.lote(100) == ()


def test_recien_al_confirmar_se_borra() -> None:
    outbox = Outbox()
    outbox.encolar(cierre(0))
    outbox.encolar(latido(1))
    lote = outbox.lote(2)
    assert outbox.confirmar(evento.event_id for evento in lote) == 2
    assert len(outbox) == 0
    assert outbox.en_vuelo == 0


def test_confirmar_algo_que_no_esta_en_vuelo_no_cuenta() -> None:
    """El servidor puede responder dos veces por el mismo lote: eso no es un error."""
    outbox = Outbox()
    outbox.encolar(cierre(0))
    (uno,) = outbox.lote(1)
    assert outbox.confirmar([uno.event_id]) == 1
    assert outbox.confirmar([uno.event_id]) == 0


def test_lo_que_falla_vuelve_al_frente_y_en_su_orden() -> None:
    """Al frente y no al final: el servidor tiene que poder ver el hueco mientras existe."""
    outbox = Outbox()
    for evento in (cierre(0), latido(1)):
        outbox.encolar(evento)
    lote = outbox.lote(2)
    outbox.encolar(viaje(2))
    assert outbox.devolver(evento.event_id for evento in reversed(lote)) == 2
    assert [evento.seq for evento in outbox] == [0, 1, 2]
    assert outbox.en_vuelo == 0


def test_un_envio_parcial_confirma_unos_y_devuelve_otros() -> None:
    """El corte a mitad de lote: el servidor aceptó dos y el tercero se cortó."""
    outbox = Outbox()
    for evento in (cierre(0), latido(1), viaje(2)):
        outbox.encolar(evento)
    uno, dos, tres = outbox.lote(3)
    assert outbox.confirmar([uno.event_id, dos.event_id]) == 2
    assert outbox.devolver([tres.event_id]) == 1
    assert [evento.seq for evento in outbox] == [2]
    assert len(outbox) == 1


def test_devolver_algo_que_nunca_salio_no_lo_inventa() -> None:
    outbox = Outbox()
    assert outbox.devolver([cierre(0).event_id]) == 0
    assert len(outbox) == 0


def test_lo_que_esta_en_vuelo_sigue_contando_como_pendiente() -> None:
    """`pending_events` del latido no puede bajar porque un lote salió sin confirmarse."""
    outbox = Outbox(capacidad=2)
    outbox.encolar(latido(0))
    outbox.encolar(cierre(1))
    outbox.lote(2)
    assert len(outbox) == 2
    assert outbox.lleno


def test_un_lote_en_vuelo_no_se_descarta_para_hacer_espacio() -> None:
    """Descartar algo que se está enviando sería descartar algo que el servidor sí recibió.

    El precio se ve en esta capacidad de uno: la detección que llega se pierde porque el
    latido que ya salió todavía ocupa lugar. Con una capacidad de verdad el lote en vuelo es
    una fracción de la cola, pero el orden de prioridades es este y conviene verlo escrito.
    """
    outbox = Outbox(capacidad=1)
    outbox.encolar(latido(0))
    outbox.lote(1)
    (descartado,) = outbox.encolar(cierre(1))
    assert descartado.kind == "prolonged_eye_closure"
    assert outbox.en_vuelo == 1
