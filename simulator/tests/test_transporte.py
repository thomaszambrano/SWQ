"""El otro lado: deduplica por `event_id`, reordena por `seq` y deja ver los huecos."""

from banco import EQUIPO, OTRO_EQUIPO, cierre, falla, latido, viaje

from swq_contracts import DeviceFault
from swq_simulator import ServidorEnMemoria


def test_lo_que_acepta_lo_confirma_por_id() -> None:
    servidor = ServidorEnMemoria()
    lote = (cierre(0), latido(1))
    assert servidor.enviar(lote).aceptados == tuple(evento.event_id for evento in lote)
    assert len(servidor) == 2


def test_el_mismo_lote_dos_veces_se_guarda_una() -> None:
    """La promesa que hace idempotente a la entrega *al menos una vez*."""
    servidor = ServidorEnMemoria()
    lote = (cierre(0), latido(1))
    servidor.enviar(lote)
    servidor.enviar(lote)
    assert len(servidor) == 2
    assert servidor.entregas == 4
    assert servidor.duplicados == 2


def test_el_orden_de_llegada_no_es_la_historia() -> None:
    """Si el servidor contara la historia por orden de llegada, `seq` no serviría de nada."""
    servidor = ServidorEnMemoria()
    servidor.enviar((latido(2), cierre(0), viaje(1)))
    assert [evento.seq for evento in servidor.eventos] == [0, 1, 2]


def test_se_puede_preguntar_por_tipo() -> None:
    servidor = ServidorEnMemoria()
    servidor.enviar((cierre(0), latido(1), cierre(2)))
    assert [evento.seq for evento in servidor.de_tipo("prolonged_eye_closure")] == [0, 2]


def test_una_secuencia_completa_no_tiene_huecos() -> None:
    servidor = ServidorEnMemoria()
    servidor.enviar((cierre(0), latido(1), viaje(2)))
    assert servidor.huecos() == {}


def test_un_hueco_dice_desde_donde_hasta_donde() -> None:
    servidor = ServidorEnMemoria()
    servidor.enviar((cierre(0), latido(1), cierre(5), latido(9)))
    assert servidor.huecos() == {EQUIPO: ((2, 4), (6, 8))}


def test_los_huecos_son_de_cada_equipo() -> None:
    """Dos equipos con secuencias independientes no se mezclan en un hueco inventado."""
    servidor = ServidorEnMemoria()
    servidor.enviar((cierre(0), cierre(0, OTRO_EQUIPO), cierre(1), cierre(4, OTRO_EQUIPO)))
    assert servidor.huecos() == {OTRO_EQUIPO: ((1, 3),)}


def test_un_hueco_con_storage_full_es_un_descarte_declarado() -> None:
    """La consecuencia del ADR 020: el hueco acompañado se lee distinto que el hueco solo."""
    servidor = ServidorEnMemoria()
    servidor.enviar((cierre(0), falla(1), cierre(5)))
    assert servidor.huecos() == {EQUIPO: ((2, 4),)}
    assert len(servidor.descartes_declarados()) == 1


def test_otra_falla_del_equipo_no_explica_un_hueco() -> None:
    servidor = ServidorEnMemoria()
    servidor.enviar((cierre(0), falla(1, DeviceFault.CAMERA), cierre(5)))
    assert servidor.descartes_declarados() == ()
