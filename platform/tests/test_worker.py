"""El worker, probado contra Postgres de verdad y por el lazo completo.

Casi ninguna de estas pruebas llama al manejador directamente: escriben una fila en el
`outbox` —como la escribiría la ingesta— y corren `una_pasada`, que es el camino que corre
en producción. Es a propósito: lo que más fácil se rompe en esta pieza no es la regla de
agrupación sino el acuerdo entre el lazo y el manejador —qué se publica, qué se deshace, qué
sube `attempts`— y eso no se ve llamando a `agrupar`.

La ventana y el tope entran por parámetro en cada prueba, con valores de minutos que no son
los de producción. Es la razón por la que la regla es un valor y no una constante (ADR 030):
una prueba de agrupación con la ventana de diez minutos de verdad tendría que mover el reloj
o esperar.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text

from swq_platform.worker import Efecto, ReglaDeAgrupacion, ReglaDelWorker, Veredicto, una_pasada
from swq_platform.worker.lazo import Aviso, TemaSinManejador, _manejar, correr

from . import filas

INICIO = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
"""La hora del primer evento de cada prueba. Fija y no `now()`: un caso que se abre a la
hora del evento y un plazo que sale de ahí sólo se pueden afirmar si la hora es conocida."""


def regla(**cambios: Any) -> ReglaDelWorker:
    """La regla de las pruebas: ventana de diez minutos, tope de treinta, escala con tres.

    El tope es más corto que el de producción para que una prueba pueda cruzarlo con cuatro
    eventos en vez de con una hora de eventos.
    """
    agrupacion = ReglaDeAgrupacion(
        ventana=timedelta(minutes=10),
        tope=timedelta(minutes=30),
        eventos_para_escalar=3,
        **cambios,
    )
    return ReglaDelWorker(agrupacion=agrupacion)


@pytest.fixture
def turno(motor: Engine) -> UUID:
    """Un equipo y un turno abierto, que es el mínimo para que una detección se agrupe."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        return filas.turno(conexion)


def _detectar(
    motor: Engine,
    *,
    turno: UUID | None,
    seq: int,
    minuto: int = 0,
    severity: str = "critical",
    kind: str = "prolonged_eye_closure",
    family: str = "drowsiness",
) -> UUID:
    """Un evento de detección guardado y anunciado, como lo deja la ingesta."""
    with motor.begin() as conexion:
        identificador = filas.evento(
            conexion,
            seq=seq,
            kind=kind,
            family=family,
            severity=severity,
            shift_id=turno,
            occurred_at=INICIO + timedelta(minutes=minuto),
            payload={"kind": kind} if kind != "prolonged_eye_closure" else None,
        )
        filas.aviso(conexion, event_id=identificador)
        return identificador


def _uno(motor: Engine, consulta: str, **parametros: Any) -> Any:
    with motor.connect() as conexion:
        return conexion.execute(text(consulta), parametros or None).first()


def _escalar(motor: Engine, consulta: str, **parametros: Any) -> Any:
    with motor.connect() as conexion:
        return conexion.execute(text(consulta), parametros or None).scalar()


def _casos(motor: Engine) -> list[Any]:
    with motor.connect() as conexion:
        return list(
            conexion.execute(
                text(
                    "select id, state, severity, opened_at, sla_due_at, shift_id "
                    "from cases order by opened_at"
                )
            )
        )


# ------------------------------------------------------------------ abrir y agrupar


def test_una_deteccion_abre_un_caso(motor: Engine, turno: UUID) -> None:
    evento = _detectar(motor, turno=turno, seq=1)

    tanda = una_pasada(motor, regla())

    assert tanda.procesados == 1
    assert tanda.fallidos == 0
    assert tanda.efectos[Efecto.ABRIO_CASO] == 1

    casos = _casos(motor)
    assert len(casos) == 1
    caso = casos[0]
    assert caso.state == "open"
    assert caso.severity == "critical"
    assert caso.shift_id == turno
    assert caso.opened_at == INICIO, "la apertura es la hora del hecho, no la del worker"
    assert caso.sla_due_at == INICIO + timedelta(minutes=5)

    assert (
        _escalar(
            motor,
            "select count(*) from case_events where case_id = :c and event_id = :e",
            c=caso.id,
            e=evento,
        )
        == 1
    )
    actividad = _uno(motor, "select action, actor, note from case_activities")
    assert actividad.action == "opened"
    assert actividad.actor is None, "el actor es el sistema, y eso se escribe como nulo"
    assert "prolonged_eye_closure" in actividad.note


def test_dos_detecciones_cercanas_son_el_mismo_caso(motor: Engine, turno: UUID) -> None:
    """La razón de ser de todo esto: un conductor con sueño produce una ráfaga, y cuarenta
    filas en la cola de la consola son cuarenta filas que nadie atiende."""
    _detectar(motor, turno=turno, seq=1, minuto=0)
    _detectar(motor, turno=turno, seq=2, minuto=3)
    _detectar(motor, turno=turno, seq=3, minuto=7)

    tanda = una_pasada(motor, regla())

    assert tanda.procesados == 3
    assert tanda.efectos[Efecto.ABRIO_CASO] == 1
    assert tanda.efectos[Efecto.AGREGO_AL_CASO] == 2
    assert len(_casos(motor)) == 1
    assert _escalar(motor, "select count(*) from case_events") == 3


def test_dos_detecciones_lejanas_son_dos_casos(motor: Engine, turno: UUID) -> None:
    _detectar(motor, turno=turno, seq=1, minuto=0)
    _detectar(motor, turno=turno, seq=2, minuto=25)

    una_pasada(motor, regla())

    casos = _casos(motor)
    assert len(casos) == 2
    assert [caso.opened_at for caso in casos] == [INICIO, INICIO + timedelta(minutes=25)]


def test_la_ventana_se_mide_desde_el_ultimo_evento_del_caso(motor: Engine, turno: UUID) -> None:
    """Tres eventos a ocho minutos uno de otro con ventana de diez: un solo caso, aunque el
    último esté a dieciséis minutos de la apertura. Medida desde la apertura, esta ráfaga se
    partiría en dos y el despachador vería dos sustos donde hubo uno."""
    for indice, minuto in enumerate((0, 8, 16)):
        _detectar(motor, turno=turno, seq=indice + 1, minuto=minuto)

    una_pasada(motor, regla())

    assert len(_casos(motor)) == 1


def test_el_tope_corta_la_cadena(motor: Engine, turno: UUID) -> None:
    """Y la misma ráfaga, estirada más allá del tope, se parte. Un caso que no termina no es
    trabajo: dos casos consecutivos del mismo turno son la señal de interrumpirlo."""
    for indice, minuto in enumerate((0, 8, 16, 24, 32)):
        _detectar(motor, turno=turno, seq=indice + 1, minuto=minuto)

    una_pasada(motor, regla())

    casos = _casos(motor)
    assert len(casos) == 2
    assert casos[1].opened_at == INICIO + timedelta(minutes=32)


def test_un_evento_viejo_que_llega_tarde_se_pega_a_su_caso(motor: Engine, turno: UUID) -> None:
    """La ventana se mira a los dos lados. Un lote que estuvo tres horas en el outbox del
    equipo entra al caso al que pertenece en vez de abrir uno nuevo, y la apertura del caso
    **no** se mueve hacia atrás: el plazo ya corrió, y recalcularlo inventaría un
    incumplimiento que no ocurrió."""
    _detectar(motor, turno=turno, seq=5, minuto=10)
    una_pasada(motor, regla())
    _detectar(motor, turno=turno, seq=2, minuto=4)

    una_pasada(motor, regla())

    casos = _casos(motor)
    assert len(casos) == 1
    assert casos[0].opened_at == INICIO + timedelta(minutes=10)
    assert _escalar(motor, "select count(*) from case_events") == 2


def test_un_caso_resuelto_no_recibe_mas_eventos(motor: Engine, turno: UUID) -> None:
    """Si llega un evento después de que alguien cerró el caso, es un hecho que nadie
    atendió y merece el suyo."""
    _detectar(motor, turno=turno, seq=1, minuto=0)
    una_pasada(motor, regla())
    with motor.begin() as conexion:
        conexion.execute(text("update cases set state = 'resolved', resolved_at = now()"))
    _detectar(motor, turno=turno, seq=2, minuto=2)

    una_pasada(motor, regla())

    assert len(_casos(motor)) == 2


def test_un_turno_distinto_es_un_caso_distinto(motor: Engine, turno: UUID) -> None:
    """El turno es la llave porque es la unidad que tiene dueño (ADR 014). Agrupar por equipo
    juntaría dos conductores que se relevaron en la misma cabina."""
    with motor.begin() as conexion:
        otro = filas.turno(conexion)
    _detectar(motor, turno=turno, seq=1, minuto=0)
    _detectar(motor, turno=otro, seq=2, minuto=1)

    una_pasada(motor, regla())

    assert len(_casos(motor)) == 2


# ----------------------------------------------------------------------- severidad


def test_la_severidad_del_caso_es_la_del_peor_evento(motor: Engine, turno: UUID) -> None:
    _detectar(motor, turno=turno, seq=1, minuto=0, severity="warning")
    _detectar(motor, turno=turno, seq=2, minuto=2, severity="critical")
    _detectar(motor, turno=turno, seq=3, minuto=4, severity="warning")

    una_pasada(motor, regla())

    assert _casos(motor)[0].severity == "critical"


def test_la_cantidad_sube_un_escalon(motor: Engine, turno: UUID) -> None:
    """Dos advertencias pueden ser el mismo bache; tres en una ventana no."""
    _detectar(motor, turno=turno, seq=1, minuto=0, severity="warning")
    una_pasada(motor, regla())
    assert _casos(motor)[0].severity == "warning"

    _detectar(motor, turno=turno, seq=2, minuto=2, severity="warning")
    una_pasada(motor, regla())
    assert _casos(motor)[0].severity == "warning", "dos advertencias no son una crítica"

    _detectar(motor, turno=turno, seq=3, minuto=4, severity="warning")
    una_pasada(motor, regla())
    assert _casos(motor)[0].severity == "critical"


def test_el_plazo_se_aprieta_cuando_la_severidad_escala(motor: Engine, turno: UUID) -> None:
    """Y sale de la apertura, no de ahora: un caso que escaló y cuyo plazo nuevo ya pasó nace
    vencido, que es exactamente lo que el despachador necesita ver. Recalcularlo desde ahora
    reiniciaría el reloj cada vez que la situación empeora, que es al revés."""
    for indice, minuto in enumerate((0, 4, 8)):
        _detectar(motor, turno=turno, seq=indice + 1, minuto=minuto, severity="warning")

    una_pasada(motor, regla())

    caso = _casos(motor)[0]
    assert caso.severity == "critical"
    assert caso.sla_due_at == INICIO + timedelta(minutes=5)
    assert caso.sla_due_at < INICIO + timedelta(minutes=8), (
        "el tercer evento llegó a los ocho minutos y el plazo del crítico vencía a los cinco: "
        "el caso nace vencido, y está bien"
    )


def test_el_escalamiento_queda_en_la_auditoria(motor: Engine, turno: UUID) -> None:
    for indice, minuto in enumerate((0, 2, 4)):
        _detectar(motor, turno=turno, seq=indice + 1, minuto=minuto, severity="warning")

    una_pasada(motor, regla())

    acciones = _escalar(
        motor, "select count(*) from case_activities where action = 'severity_changed'"
    )
    assert acciones == 1
    nota = _escalar(motor, "select note from case_activities where action = 'severity_changed'")
    assert "warning" in nota and "critical" in nota


def test_un_caso_critico_no_escala_mas(motor: Engine, turno: UUID) -> None:
    for indice, minuto in enumerate((0, 2, 4)):
        _detectar(motor, turno=turno, seq=indice + 1, minuto=minuto, severity="critical")

    una_pasada(motor, regla())

    assert _casos(motor)[0].severity == "critical"
    assert (
        _escalar(motor, "select count(*) from case_activities where action = 'severity_changed'")
        == 0
    ), "no hay a dónde escalar, así que no hay nada que anotar"


# -------------------------------------------------------------- lo que no abre caso


def test_un_latido_no_abre_caso(motor: Engine, turno: UUID) -> None:
    """`event_kinds.is_detection` es la condición. Un latido describe al equipo, no al
    conductor."""
    _detectar(motor, turno=turno, seq=1, kind="heartbeat", family="health", severity="info")

    tanda = una_pasada(motor, regla())

    assert tanda.efectos[Efecto.NO_ES_DETECCION] == 1
    assert _casos(motor) == []
    assert _escalar(motor, "select count(*) from outbox where published_at is null") == 0, (
        "no abrir caso es un final válido: el aviso se procesó"
    )


def test_una_deteccion_sin_turno_no_abre_caso(motor: Engine) -> None:
    """El turno es la llave de agrupación y `cases` no guarda el equipo, así que un caso sin
    turno no se podría volver a encontrar. Queda su línea en el log y nada más."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
    _detectar(motor, turno=None, seq=1)

    tanda = una_pasada(motor, regla())

    assert tanda.efectos[Efecto.SIN_TURNO] == 1
    assert _casos(motor) == []


def test_reprocesar_el_mismo_evento_no_lo_duplica(motor: Engine, turno: UUID) -> None:
    """Dos avisos del mismo evento es lo que pasaría si una transacción se deshiciera después
    de escribir. El segundo no agrega nada."""
    evento = _detectar(motor, turno=turno, seq=1)
    with motor.begin() as conexion:
        filas.aviso(conexion, event_id=evento)

    tanda = una_pasada(motor, regla())

    assert tanda.efectos[Efecto.ABRIO_CASO] == 1
    assert tanda.efectos[Efecto.YA_ESTABA] == 1
    assert len(_casos(motor)) == 1
    assert _escalar(motor, "select count(*) from case_events") == 1


# --------------------------------------------------------------------------- el lazo


def test_la_fila_procesada_queda_publicada_y_contada(motor: Engine, turno: UUID) -> None:
    _detectar(motor, turno=turno, seq=1)

    una_pasada(motor, regla())

    fila = _uno(motor, "select published_at, attempts from outbox")
    assert fila.published_at is not None
    assert fila.attempts == 1, "un intento también se cuenta cuando salió bien"


def test_lo_publicado_no_se_vuelve_a_procesar(motor: Engine, turno: UUID) -> None:
    _detectar(motor, turno=turno, seq=1)
    una_pasada(motor, regla())

    segunda = una_pasada(motor, regla())

    assert segunda.vacia
    assert len(_casos(motor)) == 1


def test_un_tema_sin_manejador_es_un_fallo(motor: Engine) -> None:
    """El aviso se fabrica en vez de escribirse porque hoy no hay ningún tema sin manejador:
    desde el ADR 031 el vocabulario tiene dos y los dos se atienden, y la restricción de la
    0005 no deja insertar ninguno más.

    Lo que se afirma es la red para el día que alguien agregue un tema antes que su
    manejador. Marcar la fila publicada la borraría de la cola sin que nadie la haya mirado;
    que el manejador levante la deja pendiente, contada y visible.
    """
    inventado = Aviso(
        id=1,
        topic="algo_que_nadie_atiende",
        event_id=None,
        device_id=None,
        payload={},
        attempts=0,
    )

    with motor.begin() as conexion, pytest.raises(TemaSinManejador):
        _manejar(conexion, inventado, regla())


def test_un_aviso_de_evento_sin_evento_no_se_publica(motor: Engine) -> None:
    """Un `event_ingested` sin `event_id` no se puede atender: el manejador no sabe qué
    agrupar. Es el fallo que sí puede existir en la tabla, y termina igual que cualquier
    otro —pendiente y con un intento contado—."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        filas.aviso(conexion, event_id=None)

    tanda = una_pasada(motor, regla())

    assert tanda.fallidos == 1
    assert tanda.procesados == 0
    fila = _uno(motor, "select published_at, attempts from outbox")
    assert fila.published_at is None
    assert fila.attempts == 1


def test_una_fila_que_falla_no_detiene_la_pasada(motor: Engine, turno: UUID) -> None:
    """El cursor `id > :desde` es lo que hace esto posible. Sin él, la fila que acaba de
    fallar vuelve a ser la siguiente y el worker gira sobre ella sin avanzar."""
    with motor.begin() as conexion:
        filas.aviso(conexion, event_id=None)
    _detectar(motor, turno=turno, seq=1)

    tanda = una_pasada(motor, regla())

    assert tanda.fallidos == 1
    assert tanda.procesados == 1
    assert len(_casos(motor)) == 1


def test_lo_que_el_manejador_escribio_antes_de_fallar_se_deshace(motor: Engine) -> None:
    """El `savepoint`: un aviso de hueco sin rango levanta después de haber leído, y lo que
    quede escrito no se guarda, pero el contador de intentos sí."""
    with motor.begin() as conexion:
        filas.aviso(conexion, topic="sequence_gap", event_id=None, payload={"hasta": 9})

    tanda = una_pasada(motor, regla())

    assert tanda.fallidos == 1
    fila = _uno(motor, "select published_at, attempts, payload from outbox")
    assert fila.published_at is None
    assert fila.attempts == 1
    assert "veredicto" not in fila.payload


def test_la_pasada_respeta_su_tope(motor: Engine, turno: UUID) -> None:
    """Sin tope, un worker que arranca después de un día caído se queda en la primera pasada
    y nunca llega a reportar que está vivo."""
    _detectar(motor, turno=turno, seq=1, minuto=0)
    _detectar(motor, turno=turno, seq=2, minuto=2)
    ajustada = ReglaDelWorker(agrupacion=regla().agrupacion, filas_por_pasada=1)

    primera = una_pasada(motor, ajustada)

    assert primera.procesados == 1
    assert _escalar(motor, "select count(*) from outbox where published_at is null") == 1


def test_correr_para_cuando_se_le_pide_y_duerme_solo_si_no_hubo_nada(
    motor: Engine, turno: UUID
) -> None:
    """Dormir con cola es latencia regalada: un caso crítico esperando porque el worker
    decidió descansar entre dos filas."""
    _detectar(motor, turno=turno, seq=1)
    siestas: list[float] = []
    vueltas = 0

    def parar() -> bool:
        nonlocal vueltas
        vueltas += 1
        return vueltas > 2

    correr(motor, regla(), parar=parar, dormir=siestas.append)

    assert len(_casos(motor)) == 1
    assert siestas == [regla().intervalo_s], "la primera pasada procesó; sólo la segunda durmió"


# ---------------------------------------------------------------------- los huecos


def _hueco(motor: Engine, desde: int, hasta: int) -> int:
    with motor.begin() as conexion:
        return filas.aviso(
            conexion,
            topic="sequence_gap",
            event_id=None,
            payload={"desde": desde, "hasta": hasta, "faltan": hasta - desde + 1},
        )


def test_un_hueco_que_se_lleno_no_es_perdida(motor: Engine) -> None:
    """Un lote viejo que llega tarde es exactamente esto, y es la razón por la que la ingesta
    escribe «faltaba este rango» y no «se perdió»."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        for seq in (1, 2, 3):
            filas.evento(conexion, seq=seq)
    _hueco(motor, 2, 2)

    tanda = una_pasada(motor, regla())

    assert tanda.efectos[Veredicto.SE_LLENO] == 1
    fila = _uno(motor, "select published_at, payload from outbox")
    assert fila.published_at is not None
    assert fila.payload["veredicto"] == "se_lleno"
    assert fila.payload["faltan_ahora"] == 0
    assert fila.payload["desde"] == 2, "el veredicto se suma al aviso, no lo reemplaza"


def test_un_hueco_con_la_falla_al_lado_esta_explicado(motor: Engine) -> None:
    """Un equipo que llena su outbox descarta y lo **anuncia** (ADR 020). Un hueco con esa
    falla cerca es un equipo que estuvo sin red y lo dijo: se investiga la cobertura de la
    ruta, no el software."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        filas.evento(conexion, seq=1)
        filas.evento(
            conexion,
            seq=2,
            kind="device_fault",
            family="health",
            severity="warning",
            payload=filas.falla_de_almacenamiento(),
        )
        filas.evento(conexion, seq=40)
    _hueco(motor, 3, 39)

    tanda = una_pasada(motor, regla())

    assert tanda.efectos[Veredicto.EXPLICADO] == 1
    payload = _escalar(motor, "select payload from outbox where topic = 'sequence_gap'")
    assert payload["explicado_por"] == "storage_full"
    assert payload["faltan_ahora"] == 37


def test_un_hueco_sin_explicacion_queda_marcado_como_tal(motor: Engine) -> None:
    """El único de los tres veredictos que es una mala noticia: se perdió evidencia y nadie
    sabe por qué."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        filas.evento(conexion, seq=1)
        filas.evento(conexion, seq=5)
    _hueco(motor, 2, 4)

    tanda = una_pasada(motor, regla())

    assert tanda.efectos[Veredicto.SIN_EXPLICAR] == 1
    payload = _escalar(motor, "select payload from outbox")
    assert payload["veredicto"] == "sin_explicar"
    assert payload["explicado_por"] is None


def test_la_falla_lejana_no_explica_el_hueco(motor: Engine) -> None:
    """El margen es lo que hace que «hay una falla cerca» sea una pregunta acotada. Una falla
    de hace diez mil eventos no explica el hueco de hoy."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        filas.evento(
            conexion,
            seq=1,
            kind="device_fault",
            family="health",
            severity="warning",
            payload=filas.falla_de_almacenamiento(),
        )
        filas.evento(conexion, seq=5000)
    _hueco(motor, 4000, 4002)

    tanda = una_pasada(motor, regla())

    assert tanda.efectos[Veredicto.SIN_EXPLICAR] == 1


# -------------------------------------------------------- el conductor del turno


def test_el_worker_resuelve_el_conductor_del_turno(motor: Engine) -> None:
    """La escritura que la ingesta deliberadamente no puede hacer (ADR 024). La ingesta
    guarda el código que digitó el conductor; resolverlo contra la flota es mecánico."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        conductor = filas.conductor(conexion, "CC-80210")
        identificador = uuid4()
        conexion.execute(
            text(
                "insert into shifts (id, device_id, driver_ref, started_at, created_at) "
                "values (:i, :d, 'CC-80210', :t, now())"
            ),
            {"i": identificador, "d": filas.EQUIPO, "t": INICIO},
        )
    _detectar(motor, turno=identificador, seq=1)

    una_pasada(motor, regla())

    assert _escalar(motor, "select driver_id from shifts") == conductor


def test_un_conductor_desconocido_deja_el_turno_sin_dueno(motor: Engine, turno: UUID) -> None:
    """Un `driver_ref` que no está en `drivers` es un problema de datos maestros, no una razón
    para que los eventos de ocho horas de ruta no se agrupen."""
    with motor.begin() as conexion:
        conexion.execute(text("update shifts set driver_ref = 'CC-que-no-existe'"))
    _detectar(motor, turno=turno, seq=1)

    una_pasada(motor, regla())

    assert _escalar(motor, "select driver_id from shifts") is None
    assert len(_casos(motor)) == 1


def test_no_pisa_el_conductor_que_la_consola_asigno(motor: Engine) -> None:
    """La consola puede haber corregido un código mal digitado. Sobreescribirlo con el
    original desharía la corrección en el evento siguiente."""
    with motor.begin() as conexion:
        filas.equipo(conexion)
        filas.conductor(conexion, "CC-80210")
        corregido = filas.conductor(conexion, "CC-99999")
        identificador = uuid4()
        conexion.execute(
            text(
                "insert into shifts (id, device_id, driver_id, driver_ref, started_at, "
                "created_at) values (:i, :d, :c, 'CC-80210', :t, now())"
            ),
            {"i": identificador, "d": filas.EQUIPO, "c": corregido, "t": INICIO},
        )
    _detectar(motor, turno=identificador, seq=1)

    una_pasada(motor, regla())

    assert _escalar(motor, "select driver_id from shifts") == corregido


# ------------------------------------------------------------- la regla, sin base


def test_la_regla_sale_del_entorno() -> None:
    leida = ReglaDelWorker.desde_el_entorno(
        {
            "SWQ_VENTANA_DE_AGRUPACION_MIN": "4",
            "SWQ_EVENTOS_PARA_ESCALAR": "2",
            "SWQ_INTERVALO_DEL_WORKER_S": "0.5",
        }
    )
    assert leida.agrupacion.ventana == timedelta(minutes=4)
    assert leida.agrupacion.eventos_para_escalar == 2
    assert leida.intervalo_s == 0.5
    assert leida.agrupacion.tope == timedelta(minutes=60), "lo que no se puso queda por omisión"


@pytest.mark.parametrize("valor", ["diez", "0", "-3"])
def test_una_regla_mal_escrita_falla_al_arrancar(valor: str) -> None:
    """Caer al valor por omisión sería peor: la flota correría con la ventana de siempre
    mientras alguien cree que la cambió, y eso no deja ninguna señal."""
    with pytest.raises(ValueError, match="VENTANA_DE_AGRUPACION_MIN"):
        ReglaDelWorker.desde_el_entorno({"SWQ_VENTANA_DE_AGRUPACION_MIN": valor})


def test_un_entero_no_acepta_decimales() -> None:
    with pytest.raises(ValueError, match="EVENTOS_PARA_ESCALAR"):
        ReglaDelWorker.desde_el_entorno({"SWQ_EVENTOS_PARA_ESCALAR": "2.5"})


def test_la_severidad_de_un_caso_sin_eventos_es_la_mas_baja() -> None:
    """No pasa por el camino normal —un caso nace con su evento— y aun así se contempla: una
    lista vacía que reviente detendría el lazo entero por un caso que alguien vació a mano."""
    assert ReglaDeAgrupacion().severidad_del_caso([]) == "info"
