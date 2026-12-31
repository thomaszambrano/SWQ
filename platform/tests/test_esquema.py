"""Lo que el esquema impide, probado contra un Postgres de verdad.

Cada prueba de acá corresponde a una forma concrea en que el sistema anterior perdía
información: un evento duplicado contado dos veces, una secuencia con huecos que nadie
miraba, un registro corregido a mano después del hecho, un tipo de evento que el servidor
no conocía y guardaba como texto. Lo que se verifica no es que se puedan guardar filas
—eso lo prueba cualquier `insert`— sino que las filas malas no entren.
"""

import json
from collections.abc import Iterator
from uuid import uuid4

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DatabaseError, IntegrityError

from swq_contracts import PAYLOADS
from swq_contracts.events import Detection

from . import filas


@pytest.fixture
def conexion(motor: Engine) -> Iterator[Connection]:
    """Una transacción por prueba, sin `commit`: lo que se prueba es qué acepta Postgres,
    no qué queda guardado."""
    with motor.begin() as abierta:
        yield abierta


# ---------------------------------------------------------------- el vocabulario


def test_los_tipos_de_la_base_son_exactamente_los_del_contrato(conexion: Connection) -> None:
    """La prueba de totalidad del esquema.

    `event_kinds` está sembrada con literales congelados dentro de la migración 0001, a
    propósito: una migración que leyera el contrato produciría una base distinta cada vez
    que el contrato cambia. El precio de congelarlos es que pueden quedar viejos, y esto
    es lo que se cobra ese precio. Cuando falla, lo que falta es una migración nueva: no
    se arregla editando la 0001, que ya corrió en bases que existen.
    """
    enlabase = set(
        conexion.execute(text("select kind, family, is_detection from event_kinds")).all()
    )
    delcontrato = {
        (p.model_fields["kind"].default, str(p.family), issubclass(p, Detection)) for p in PAYLOADS
    }
    assert enlabase == delcontrato


def test_un_tipo_con_la_familia_equivocada_no_entra(conexion: Connection) -> None:
    """La llave foránea es compuesta, `(kind, family)`, y no sólo `kind`.

    Si fuera sólo `kind`, la familia del sobre sería una columna libre, y un equipo con un
    bug mandaría cierres de ojos con familia `operation`. Los tableros que cuentan por
    familia —que son los que mira la operación— empezarían a mentir sin que nada falle.
    """
    with pytest.raises(IntegrityError):
        filas.equipo(conexion)
        filas.evento(conexion, family="operation")


def test_un_tipo_desconocido_no_entra_como_evento(conexion: Connection) -> None:
    filas.equipo(conexion)
    with pytest.raises(IntegrityError):
        filas.evento(
            conexion,
            kind="microsleep",
            family="drowsiness",
            payload={"kind": "microsleep"},
        )


def test_el_payload_declara_el_mismo_tipo_que_la_columna(conexion: Connection) -> None:
    """La columna `kind` es la que indexa y la que agrupa; el payload es lo que se audita.
    Si pudieran discrepar, un conteo y su evidencia dirían cosas distintas."""
    filas.equipo(conexion)
    with pytest.raises(IntegrityError):
        filas.evento(conexion, payload=filas.cierre_de_ojos(kind="gaze_off_road"))


def test_el_payload_tiene_que_ser_un_objeto(conexion: Connection) -> None:
    filas.equipo(conexion)
    with pytest.raises(DatabaseError):
        conexion.execute(
            text(
                "insert into events (event_id, device_id, seq, schema_version, occurred_at, "
                "uptime_ms, detector_version, thresholds_version, kind, family, severity, "
                "payload) values (:e, :d, 1, '1.0', :t, 1, '0.1.0', '0.1.0', "
                "'heartbeat', 'health', 'info', cast(:p as jsonb))"
            ),
            {"e": uuid4(), "d": filas.EQUIPO, "t": filas.AHORA, "p": json.dumps([1, 2])},
        )


def test_un_tema_que_nadie_atiende_no_entra_en_el_outbox(conexion: Connection) -> None:
    """El vocabulario del `outbox` es la lista de lo que el worker sabe atender (ADR 031), y
    `case_sla_due` salió de ella. Un tema sin manejador es una fila que se queda pendiente
    para siempre contando intentos; la restricción la frena en el `insert`, que es donde
    todavía hay alguien a quien devolverle el error.
    """
    filas.equipo(conexion)
    with pytest.raises(IntegrityError):
        filas.aviso(conexion, topic="case_sla_due")


def test_una_severidad_que_el_contrato_no_tiene_no_entra(conexion: Connection) -> None:
    filas.equipo(conexion)
    with pytest.raises(IntegrityError):
        filas.evento(conexion, severity="urgente")


# ------------------------------------------------------------------- identidad


def test_el_identificador_del_equipo_tiene_la_forma_del_contrato(conexion: Connection) -> None:
    """La misma expresión que valida el sobre, escrita como restricción. Está en un solo
    lugar del código (`DEVICE_ID_PATTERN`) justamente para que no se desincronice."""
    with pytest.raises(IntegrityError):
        filas.equipo(conexion, device_id="camion-3")


def test_un_evento_de_un_equipo_que_no_existe_no_entra(conexion: Connection) -> None:
    with pytest.raises(IntegrityError):
        filas.evento(conexion, device_id="dev_ffffffffffffffff")


def test_el_mismo_evento_dos_veces_es_un_solo_evento(conexion: Connection) -> None:
    """La idempotencia de la ingesta. El equipo reintenta cuando no recibe el acuse, y sin
    esto una pérdida de red se vuelve un evento de fatiga contado dos veces."""
    filas.equipo(conexion)
    identificador = filas.evento(conexion, seq=1)
    with pytest.raises(IntegrityError):
        filas.evento(conexion, event_id=identificador, seq=2)


def test_el_mismo_evento_dos_veces_con_on_conflict_no_falla(conexion: Connection) -> None:
    """Que es cómo lo va a hacer la ingesta: el reintento no es un error, es lo esperado."""
    filas.equipo(conexion)
    identificador = filas.evento(conexion)
    repetido = conexion.execute(
        text(
            "insert into events (event_id, device_id, seq, schema_version, occurred_at, "
            "uptime_ms, detector_version, thresholds_version, kind, family, severity, "
            "payload) values (:e, :d, 1, '1.0', :t, 1, '0.1.0', '0.1.0', "
            "'heartbeat', 'health', 'info', '{\"kind\": \"heartbeat\"}'::jsonb) "
            "on conflict (event_id) do nothing returning event_id"
        ),
        {"e": identificador, "d": filas.EQUIPO, "t": filas.AHORA},
    ).scalar()
    assert repetido is None
    total = conexion.execute(text("select count(*) from events")).scalar()
    assert total == 1


def test_dos_eventos_distintos_no_pueden_compartir_la_secuencia(conexion: Connection) -> None:
    """`(device_id, seq)` es única porque la detección de huecos depende de eso: si un
    equipo pudiera repetir un `seq`, un hueco quedaría tapado por un duplicado."""
    filas.equipo(conexion)
    filas.evento(conexion, seq=7)
    with pytest.raises(IntegrityError):
        filas.evento(conexion, seq=7)


# ------------------------------------------------------------------ append-only


def test_un_evento_no_se_puede_modificar(conexion: Connection) -> None:
    """El `update` sobre un evento es la forma más limpia de borrar la pista de una
    detección: la fila sigue ahí y dice otra cosa."""
    filas.equipo(conexion)
    filas.evento(conexion)
    with pytest.raises(DatabaseError):
        conexion.execute(text("update events set severity = 'info'"))


def test_un_evento_no_se_puede_borrar(conexion: Connection) -> None:
    filas.equipo(conexion)
    filas.evento(conexion)
    with pytest.raises(DatabaseError):
        conexion.execute(text("delete from events"))


def test_el_evento_tampoco_se_puede_modificar_sin_tocar_ninguna_fila(
    conexion: Connection,
) -> None:
    """El trigger es por sentencia y no por fila. Un `update` con un `where` que no
    encuentra nada también falla, y eso es lo que se quiere: lo que está prohibido es la
    operación, no su resultado."""
    with pytest.raises(DatabaseError):
        conexion.execute(text("update events set severity = 'info' where false"))


def test_la_bitacora_del_caso_no_se_puede_modificar(conexion: Connection) -> None:
    """`case_activities` es lo que se le muestra a alguien cuando pregunta por qué se
    cerró un caso. Una bitácora editable no contesta esa pregunta."""
    identificador = filas.caso(conexion)
    quien = filas.operador(conexion)
    conexion.execute(
        text("insert into case_activities (case_id, action, actor) values (:c, 'opened', :a)"),
        {"c": identificador, "a": quien},
    )
    with pytest.raises(DatabaseError):
        conexion.execute(text("update case_activities set note = 'otra cosa'"))


def test_un_caso_si_se_puede_modificar(conexion: Connection) -> None:
    """La contracara: el caso cambia de estado porque es trabajo, y el append-only es de
    la evidencia, no del trabajo."""
    identificador = filas.caso(conexion)
    conexion.execute(
        text("update cases set state = 'acknowledged', acknowledged_at = now() where id = :i"),
        {"i": identificador},
    )
    estado = conexion.execute(
        text("select state from cases where id = :i"), {"i": identificador}
    ).scalar()
    assert estado == "acknowledged"


# ----------------------------------------------------------- columnas generadas


def test_las_columnas_de_la_consola_salen_del_payload(conexion: Connection) -> None:
    """Son columnas generadas y no columnas que llena la ingesta.

    La diferencia es que no pueden desviarse: si la consola filtrara por una columna
    `duration_ms` que la ingesta copia del payload, bastaría un bug en la ingesta para que
    un cierre de 1 200 ms apareciera como uno de 120, con la evidencia correcta al lado.
    """
    filas.equipo(conexion)
    filas.evento(conexion)
    fila = conexion.execute(
        text("select duration_ms, confidence, speed_kmh, odometer_km, perclos from events")
    ).one()
    assert fila.duration_ms == 1200
    assert fila.confidence == pytest.approx(0.91)
    assert fila.speed_kmh == pytest.approx(64.0)
    assert fila.odometer_km == pytest.approx(120_345.5)
    assert fila.perclos is None


def test_la_duracion_sirve_para_los_dos_tipos_que_la_traen(conexion: Connection) -> None:
    """`closure_ms` y `duration_ms` son nombres distintos del contrato para la misma
    pregunta de la consola: cuánto duró. La columna generada une los dos."""
    filas.equipo(conexion)
    filas.evento(
        conexion,
        kind="gaze_off_road",
        family="distraction",
        payload={
            "kind": "gaze_off_road",
            "duration_ms": 2500,
            "direction": "down",
            "confidence": 0.8,
            "monitoring_quality": "good",
        },
    )
    assert conexion.execute(text("select duration_ms from events")).scalar() == 2500


def test_una_columna_generada_no_se_puede_escribir(conexion: Connection) -> None:
    filas.equipo(conexion)
    with pytest.raises(DatabaseError):
        conexion.execute(
            text(
                "insert into events (event_id, device_id, seq, schema_version, occurred_at, "
                "uptime_ms, detector_version, thresholds_version, kind, family, severity, "
                "payload, duration_ms) values (:e, :d, 1, '1.0', :t, 1, '0.1.0', '0.1.0', "
                "'heartbeat', 'health', 'info', '{\"kind\": \"heartbeat\"}'::jsonb, 99)"
            ),
            {"e": uuid4(), "d": filas.EQUIPO, "t": filas.AHORA},
        )


def test_el_perclos_se_lee_del_payload_de_su_tipo(conexion: Connection) -> None:
    filas.equipo(conexion)
    filas.evento(
        conexion,
        kind="perclos_high",
        family="drowsiness",
        payload={
            "kind": "perclos_high",
            "perclos": 0.31,
            "window_s": 60,
            "threshold": 0.15,
            "confidence": 0.77,
            "monitoring_quality": "degraded",
        },
    )
    assert conexion.execute(text("select perclos from events")).scalar() == pytest.approx(0.31)


# ---------------------------------------------------------------- particiones


def test_la_telemetria_va_a_la_particion_de_su_mes(conexion: Connection) -> None:
    filas.equipo(conexion)
    filas.telemetria(conexion, "2027-01-15T08:00:00+00:00")
    donde = conexion.execute(
        text("select tableoid::regclass::text from telemetry_samples")
    ).scalar()
    assert donde == "telemetry_samples_2027m01"


def test_la_telemetria_de_un_mes_sin_particion_no_se_pierde(conexion: Connection) -> None:
    """La partición por omisión existe para esto. Sin ella, el día que al cron se le pase
    crear la partición del mes siguiente, la ingesta empezaría a rechazar telemetría; con
    ella la fila entra y se reubica después."""
    filas.equipo(conexion)
    filas.telemetria(conexion, "2031-06-15T08:00:00+00:00")
    donde = conexion.execute(
        text("select tableoid::regclass::text from telemetry_samples")
    ).scalar()
    assert donde == "telemetry_samples_default"


def test_la_telemetria_se_lee_por_la_tabla_padre(conexion: Connection) -> None:
    filas.equipo(conexion)
    filas.telemetria(conexion, "2026-12-20T08:00:00+00:00")
    filas.telemetria(conexion, "2027-02-02T08:00:00+00:00")
    assert conexion.execute(text("select count(*) from telemetry_samples")).scalar() == 2


# ------------------------------------------------------------------ invariantes


def test_lo_monitoreado_no_puede_superar_lo_recorrido(conexion: Connection) -> None:
    """El denominador de la tasa de falsos positivos por hora sale de acá. Un viaje que
    diga que se monitorearon más kilómetros de los que se recorrieron no es un dato raro:
    es una tasa que da menos de lo que es, y el ADR 016 existe por eso."""
    filas.equipo(conexion)
    turno = filas.turno(conexion)
    with pytest.raises(IntegrityError):
        conexion.execute(
            text(
                "insert into trips (id, shift_id, started_at, distance_km, "
                "monitored_distance_km, created_at) values (:i, :t, :c, 10, 40, now())"
            ),
            {"i": uuid4(), "t": turno, "c": filas.AHORA},
        )


def test_un_caso_resuelto_tiene_cuando_se_resolvio(conexion: Connection) -> None:
    """Las dos mitades de un cierre van juntas o no van. Un caso en `resolved` sin fecha es
    exactamente el dato con el que no se puede calcular un tiempo de respuesta, que es la
    única cifra que la operación va a querer ver todas las semanas."""
    identificador = filas.caso(conexion)
    with pytest.raises(IntegrityError):
        conexion.execute(
            text("update cases set state = 'resolved' where id = :i"), {"i": identificador}
        )


def test_un_caso_asignado_tiene_a_quien(conexion: Connection) -> None:
    identificador = filas.caso(conexion)
    with pytest.raises(IntegrityError):
        conexion.execute(
            text("update cases set state = 'assigned' where id = :i"), {"i": identificador}
        )


def test_dos_equipos_no_pueden_tener_la_misma_placa(conexion: Connection) -> None:
    conexion.execute(
        text("insert into vehicles (id, plate, created_at) values (:i, 'ABC123', now())"),
        {"i": uuid4()},
    )
    with pytest.raises(IntegrityError):
        conexion.execute(
            text("insert into vehicles (id, plate, created_at) values (:i, 'ABC123', now())"),
            {"i": uuid4()},
        )
