"""La ingesta de punta a punta: contra Postgres de verdad y por HTTP de verdad.

No hay dobles acá. El endpoint es el único lugar del sistema donde entra algo de afuera, y
casi todo lo que tiene que garantizar es una propiedad de la base —idempotencia por
`event_id`, llaves foráneas, permisos por columna— o del protocolo. Una prueba con un repo
simulado diría que todo está bien sobre un comportamiento que nadie va a desplegar.

Están agrupadas por la pregunta que contestan:

1. **La identidad** — qué distingue un secreto malo de un token vencido de un equipo
   revocado. Son tres respuestas distintas porque el equipo hace tres cosas distintas
   (ADR 027).
2. **El lote** — que un evento malo no arrastre a los buenos, y que un duplicado se acepte
   (ADR 028).
3. **Lo que no se entiende** — un tipo desconocido se guarda textual; un tipo conocido con
   datos inválidos se rechaza.
4. **Lo que nadie más va a notar** — el hueco en `seq`, la salud del equipo.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from swq_contracts.ids import new_event_id
from swq_platform.db.dsn import para_sqlalchemy
from swq_platform.db.permisos import INGESTA
from swq_platform.ingest_api import crear
from swq_platform.ingest_api.identidad import enrolar
from swq_platform.shared.configuracion import para_pruebas
from swq_platform.shared.secretos import huella

from .filas import EQUIPO, equipo

OTRO_EQUIPO = "dev_fedcba9876543210"
CUANDO = "2026-12-09T10:00:00+00:00"
TOPE_DE_EVENTOS = 50
CLAVE_DE_PRUEBA = "prueba"


# ----------------------------------------------------------------------- lo que se manda


def sobre(payload: dict[str, Any], **cambios: Any) -> dict[str, Any]:
    """Un sobre válido alrededor del payload que se le pase.

    La `family` sale del `kind` y no se pasa a mano: el contrato valida que correspondan, y
    una prueba que las contradijera estaría probando el contrato y no la ingesta.
    """
    return {
        "schema_version": "1.0",
        "event_id": str(new_event_id()),
        "device_id": EQUIPO,
        "seq": 1,
        "occurred_at": CUANDO,
        "uptime_ms": 60_000,
        "detector_version": "0.1.0",
        "thresholds_version": "0.1.0",
        "family": FAMILIAS[payload["kind"]],
        "severity": "critical",
        "payload": payload,
    } | cambios


FAMILIAS = {
    "prolonged_eye_closure": "drowsiness",
    "shift_start": "operation",
    "shift_end": "operation",
    "trip_start": "operation",
    "trip_end": "operation",
    "heartbeat": "health",
    "device_fault": "health",
}


def cierre_de_ojos(**cambios: Any) -> dict[str, Any]:
    return {
        "kind": "prolonged_eye_closure",
        "closure_ms": 1200,
        "eye": "both",
        "confidence": 0.91,
        "monitoring_quality": "good",
        "speed_kmh": 64.0,
        "odometer_km": 120_345.5,
    } | cambios


def latido(**cambios: Any) -> dict[str, Any]:
    return {
        "kind": "heartbeat",
        "uptime_s": 3600,
        "storage_free_mb": 2048,
        "pending_events": 7,
        "monitoring_state": "active",
        "battery_pct": 88,
    } | cambios


# ------------------------------------------------------------------------- el andamiaje


@pytest.fixture
def app(motor: Engine) -> Any:
    return crear(
        config=para_pruebas(servicio="ingest-api", maximo_de_eventos_por_lote=TOPE_DE_EVENTOS),
        motor=motor,
    )


@pytest.fixture
def cliente(app: Any) -> Iterator[TestClient]:
    with TestClient(app) as abierto:
        yield abierto


@pytest.fixture
def secreto(motor: Engine) -> str:
    """Un equipo aprovisionado, con su credencial puesta como lo haría el operador.

    La clave se acuña acá y no se escribe en ninguna parte: una clave en el repositorio es
    una clave filtrada, y por eso tampoco la crea la migración.
    """
    with motor.begin() as conexion:
        equipo(conexion)
        equipo(conexion, OTRO_EQUIPO)
        return enrolar(conexion, EQUIPO)


@pytest.fixture
def token(cliente: TestClient, secreto: str) -> str:
    respuesta = cliente.post("/v1/token", json={"device_id": EQUIPO, "secret": secreto})
    assert respuesta.status_code == 200, respuesta.text
    return str(respuesta.json()["token"])


def ingerir(cliente: TestClient, token: str, lote: list[dict[str, Any]]) -> Any:
    return cliente.post(
        "/v1/eventos",
        content=json.dumps(lote),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )


def uno(motor: Engine, consulta: str, **parametros: Any) -> Any:
    with motor.begin() as conexion:
        return conexion.execute(text(consulta), parametros).scalar()


def filas_de(motor: Engine, consulta: str, **parametros: Any) -> list[Any]:
    with motor.begin() as conexion:
        return list(conexion.execute(text(consulta), parametros).all())


# ========================================================================== la identidad


def test_la_credencial_se_cambia_por_un_token(cliente: TestClient, secreto: str) -> None:
    respuesta = cliente.post("/v1/token", json={"device_id": EQUIPO, "secret": secreto})
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["token_type"] == "Bearer"
    assert len(cuerpo["token"]) >= 40
    assert cuerpo["expires_at"] > CUANDO


def test_el_token_no_se_guarda_en_claro(cliente: TestClient, token: str, motor: Engine) -> None:
    """Un volcado de `device_tokens` no debe alcanzar para hablar como un equipo."""
    guardados = [h for (h,) in filas_de(motor, "select token_hash from device_tokens")]
    assert guardados == [huella(token)]
    assert token not in guardados


def test_un_secreto_que_no_es_el_suyo_no_emite_token(cliente: TestClient, secreto: str) -> None:
    respuesta = cliente.post(
        "/v1/token", json={"device_id": EQUIPO, "secret": secreto[:-4] + "xxxx"}
    )
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:credencial-invalida"


def test_un_equipo_sin_credencial_se_rechaza_igual_que_uno_con_secreto_malo(
    cliente: TestClient, secreto: str
) -> None:
    """La misma respuesta a propósito: distinguirlas diría qué equipos existen."""
    respuesta = cliente.post("/v1/token", json={"device_id": OTRO_EQUIPO, "secret": secreto})
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:credencial-invalida"


def test_un_equipo_revocado_no_recibe_token(
    cliente: TestClient, secreto: str, motor: Engine
) -> None:
    with motor.begin() as conexion:
        conexion.execute(
            text("update devices set revoked_at = now() where device_id = :d"), {"d": EQUIPO}
        )
    respuesta = cliente.post("/v1/token", json={"device_id": EQUIPO, "secret": secreto})
    assert respuesta.status_code == 403
    assert respuesta.json()["type"] == "urn:swq:error:equipo-revocado"


def test_sin_cabecera_no_se_ingiere(cliente: TestClient, secreto: str) -> None:
    respuesta = cliente.post("/v1/eventos", content="[]")
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:sin-credencial"


def test_un_token_inventado_no_sirve(cliente: TestClient, secreto: str) -> None:
    respuesta = ingerir(cliente, "no-soy-un-token", [])
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:credencial-invalida"


def test_un_token_vencido_se_distingue_de_uno_invalido(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """Son dos `401` distintos porque el equipo aprende cosas distintas: con el vencido ya
    sabe que su credencial sirve, y sólo tiene que volver a `/token`."""
    with motor.begin() as conexion:
        conexion.execute(text("update device_tokens set expires_at = now() - interval '1 second'"))
    respuesta = ingerir(cliente, token, [sobre(cierre_de_ojos())])
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:token-vencido"


def test_revocar_un_equipo_surte_efecto_en_la_peticion_siguiente(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """Es lo que se compró con verificar contra la base en vez de firmar un JWT (ADR 027):
    el token sigue siendo válido y el equipo igual deja de entrar."""
    assert ingerir(cliente, token, [sobre(cierre_de_ojos())]).status_code == 200
    with motor.begin() as conexion:
        conexion.execute(
            text("update devices set revoked_at = now() where device_id = :d"), {"d": EQUIPO}
        )
    respuesta = ingerir(cliente, token, [sobre(cierre_de_ojos(), seq=2)])
    assert respuesta.status_code == 403
    assert respuesta.json()["type"] == "urn:swq:error:equipo-revocado"


# =============================================================================== el lote


def test_un_evento_valido_se_guarda_con_la_hora_del_servidor(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    evento = sobre(cierre_de_ojos())
    respuesta = ingerir(cliente, token, [evento])
    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "accepted": [evento["event_id"]],
        "rejected": [],
        "stored": 1,
        "unknown": 0,
    }
    fila = filas_de(
        motor,
        "select received_at is not null, clock_skew_ms is not null, "
        "occurred_at = :t, payload ->> 'kind' from events",
        t=CUANDO,
    )
    assert fila == [(True, True, True, "prolonged_eye_closure")]


def test_el_device_id_sale_del_token_y_no_del_sobre(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """El del sobre viaja sólo para poder auditar un equipo que afirma ser otro (ADR 005),
    y cuando no coinciden se rechaza en vez de corregirse: un evento atribuido a quien no
    lo mandó es peor que uno que no entró."""
    evento = sobre(cierre_de_ojos(), device_id=OTRO_EQUIPO)
    respuesta = ingerir(cliente, token, [evento])
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["accepted"] == []
    assert cuerpo["rejected"][0]["type"] == "urn:swq:error:equipo-suplantado"
    assert uno(motor, "select count(*) from events") == 0


def test_el_mismo_lote_dos_veces_guarda_una_y_acepta_las_dos(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """Un duplicado va en `accepted` y no en `rejected`: si no, el único lote que importa
    —el que se reintenta después de un corte— sería el que falla (ADR 028)."""
    lote = [sobre(cierre_de_ojos())]
    primera = ingerir(cliente, token, lote).json()
    segunda = ingerir(cliente, token, lote).json()
    assert primera["stored"] == 1
    assert segunda["stored"] == 0
    assert segunda["accepted"] == primera["accepted"]
    assert segunda["rejected"] == []
    assert uno(motor, "select count(*) from events") == 1


def test_un_lote_reintentado_no_vuelve_a_anunciar(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    lote = [sobre(cierre_de_ojos())]
    ingerir(cliente, token, lote)
    ingerir(cliente, token, lote)
    assert uno(motor, "select count(*) from outbox where topic = 'event_ingested'") == 1


def test_un_evento_invalido_no_arrastra_a_los_buenos(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    bueno = sobre(cierre_de_ojos(), seq=1)
    malo = sobre(cierre_de_ojos(confidence=7.0), seq=2)
    otro_bueno = sobre(cierre_de_ojos(), seq=3)
    cuerpo = ingerir(cliente, token, [bueno, malo, otro_bueno]).json()
    assert cuerpo["stored"] == 2
    assert sorted(cuerpo["accepted"]) == sorted([bueno["event_id"], otro_bueno["event_id"]])
    assert len(cuerpo["rejected"]) == 1
    rechazado = cuerpo["rejected"][0]
    assert rechazado["indice"] == 1
    assert rechazado["type"] == "urn:swq:error:evento-invalido"


def test_el_rechazo_dice_donde_falló_y_no_qué_venía(cliente: TestClient, token: str) -> None:
    """El ADR 026 aplicado al rechazo por evento: la entrada no se refleja."""
    malo = sobre(cierre_de_ojos(confidence=7.0))
    rechazado = ingerir(cliente, token, [malo]).json()["rejected"][0]
    serializado = json.dumps(rechazado)
    assert "confidence" in serializado
    assert "7.0" not in serializado
    assert all(set(falla) == {"loc", "type", "msg"} for falla in rechazado["errores"])


def test_una_seq_reusada_cae_sola(cliente: TestClient, token: str, motor: Engine) -> None:
    """Un `event_id` nuevo con una `seq` ya usada no es un duplicado: es firmware que
    reusó la secuencia, y la secuencia es lo que hace visible la pérdida."""
    ingerir(cliente, token, [sobre(cierre_de_ojos(), seq=1)])
    cuerpo = ingerir(
        cliente, token, [sobre(cierre_de_ojos(), seq=1), sobre(cierre_de_ojos(), seq=2)]
    ).json()
    assert cuerpo["stored"] == 1
    assert [r["type"] for r in cuerpo["rejected"]] == ["urn:swq:error:seq-repetida"]
    assert uno(motor, "select count(*) from events") == 2


def test_un_lote_mas_grande_que_el_tope_se_rechaza_entero(cliente: TestClient, token: str) -> None:
    lote = [sobre(cierre_de_ojos(), seq=i) for i in range(TOPE_DE_EVENTOS + 1)]
    respuesta = ingerir(cliente, token, lote)
    assert respuesta.status_code == 413
    cuerpo = respuesta.json()
    assert cuerpo["type"] == "urn:swq:error:lote-demasiado-largo"
    assert cuerpo["maximo"] == TOPE_DE_EVENTOS


def test_un_cuerpo_que_no_es_un_arreglo_se_rechaza(cliente: TestClient, token: str) -> None:
    respuesta = cliente.post(
        "/v1/eventos",
        content='{"kind": "heartbeat"}',
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    assert respuesta.status_code == 400
    assert respuesta.json()["type"] == "urn:swq:error:cuerpo-ilegible"


def test_un_lote_vacio_no_es_un_error(cliente: TestClient, token: str) -> None:
    """Pasa: un equipo que se despierta sin nada que entregar no es un cliente roto."""
    respuesta = ingerir(cliente, token, [])
    assert respuesta.status_code == 200
    assert respuesta.json() == {"accepted": [], "rejected": [], "stored": 0, "unknown": 0}


# ================================================================ lo que no se entiende


def desconocido(**cambios: object) -> dict[str, object]:
    """Un sobre impecable con un `kind` que este contrato no conoce.

    El sobre tiene que ser valido: un tipo nuevo es un equipo del futuro, y cualquier otra
    falla significa que el evento esta mal mas alla de ser nuevo. La familia va conocida
    aca; que una familia nueva tambien se tolere lo prueba `swq_contracts`.
    """
    return {
        "schema_version": "1.0",
        "event_id": str(new_event_id()),
        "device_id": EQUIPO,
        "seq": 1,
        "occurred_at": CUANDO,
        "uptime_ms": 60_000,
        "detector_version": "0.1.0",
        "thresholds_version": "0.1.0",
        "family": "drowsiness",
        "severity": "warning",
        "payload": {"kind": "yawn_detected", "mouth_open_ms": 900, "yawns_per_hour": 11},
    } | cambios


def como_llego(evento: dict[str, object]) -> str:
    """El evento serializado con un espaciado que nadie reproduce por accidente.

    Es el unico modo de probar que `raw_json` guardo el texto original: si la ingesta
    reserializara el evento, el resultado tendria el espaciado de `json.dumps` por omision
    y no este.
    """
    return json.dumps(evento, separators=(" , ", " :  "))


def test_un_tipo_desconocido_se_guarda_textual(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """Byte por byte, sin pasar por `dict`: lo que se guarda tiene que ser lo que llego,
    porque es lo unico con lo que alguien va a poder reconstruirlo despues."""
    evento = desconocido()
    crudo = como_llego(evento)
    respuesta = cliente.post(
        "/v1/eventos",
        content=f"[{crudo}]",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "accepted": [evento["event_id"]],
        "rejected": [],
        "stored": 0,
        "unknown": 1,
    }
    assert filas_de(
        motor,
        "select kind, family, claimed_event_id, claimed_device_id, raw_json from unknown_events",
    ) == [("yawn_detected", "drowsiness", evento["event_id"], EQUIPO, crudo)]


def test_un_tipo_desconocido_dos_veces_se_guarda_una(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """Por `claimed_event_id`, con el unico parcial de `unknown_events`: el reintento de un
    lote con eventos nuevos tiene que ser tan idempotente como el de uno conocido."""
    crudo = f"[{como_llego(desconocido())}]"
    cabeceras = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    assert cliente.post("/v1/eventos", content=crudo, headers=cabeceras).status_code == 200
    assert cliente.post("/v1/eventos", content=crudo, headers=cabeceras).status_code == 200
    assert uno(motor, "select count(*) from unknown_events") == 1


def test_un_tipo_conocido_con_datos_invalidos_no_se_guarda_crudo(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """Es la regla que separa «tolerante a versiones» de «no valida nada»: lo nuevo se
    guarda, lo roto se rechaza."""
    ingerir(cliente, token, [sobre(cierre_de_ojos(closure_ms=-5))])
    assert uno(motor, "select count(*) from unknown_events") == 0
    assert uno(motor, "select count(*) from events") == 0


# ====================================================== lo que nadie más va a notar


def test_el_turno_lo_abre_el_shift_start(cliente: TestClient, token: str, motor: Engine) -> None:
    turno = str(uuid4())
    evento = sobre(
        {"kind": "shift_start", "driver_ref": "EMP-4471", "method": "nfc_card"},
        severity="info",
        shift_id=turno,
    )
    assert ingerir(cliente, token, [evento]).json()["stored"] == 1
    assert filas_de(motor, "select driver_ref, identification_method, driver_id from shifts") == [
        ("EMP-4471", "nfc_card", None)
    ]


def test_un_evento_sin_su_shift_start_abre_un_turno_minimo(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """El turno no siempre viene en el mismo lote que su apertura, y `events.shift_id` es
    una llave foránea: sin la fila, el evento no entra. `driver_ref` queda nulo porque la
    ingesta no tiene `update` sobre esa columna (ADR 024), y el dato está en el payload del
    `shift_start` que sí se guardó."""
    turno = str(uuid4())
    assert ingerir(cliente, token, [sobre(cierre_de_ojos(), shift_id=turno)]).json()["stored"] == 1
    assert filas_de(motor, "select id, driver_ref from shifts") == [(UUID(turno), None)]


def test_el_shift_end_cierra_el_turno_una_sola_vez(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    turno = str(uuid4())
    cierre = sobre(
        {"kind": "shift_end", "reason": "driver_action", "duration_s": 28_800},
        severity="info",
        shift_id=turno,
        seq=1,
    )
    ingerir(cliente, token, [cierre])
    primero = uno(motor, "select ended_at from shifts")
    otro_cierre = sobre(
        {"kind": "shift_end", "reason": "timeout", "duration_s": 60},
        severity="info",
        shift_id=turno,
        seq=2,
        occurred_at="2026-12-09T22:00:00+00:00",
    )
    ingerir(cliente, token, [otro_cierre])
    assert uno(motor, "select ended_at from shifts") == primero
    assert uno(motor, "select end_reason from shifts") == "driver_action"


def test_el_hueco_en_la_secuencia_se_reporta_al_outbox(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    ingerir(cliente, token, [sobre(cierre_de_ojos(), seq=1)])
    ingerir(cliente, token, [sobre(cierre_de_ojos(), seq=5)])
    avisos = filas_de(
        motor, "select payload from outbox where topic = 'sequence_gap' order by created_at"
    )
    assert [p for (p,) in avisos] == [{"desde": 2, "hasta": 4, "faltan": 3}]


def test_el_mismo_hueco_no_se_reporta_dos_veces(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """Un lote reintentado no debe inundar la cola que después lee el worker."""
    ingerir(cliente, token, [sobre(cierre_de_ojos(), seq=1)])
    lote = [sobre(cierre_de_ojos(), seq=5)]
    ingerir(cliente, token, lote)
    ingerir(cliente, token, lote)
    assert uno(motor, "select count(*) from outbox where topic = 'sequence_gap'") == 1


def test_un_lote_contiguo_no_reporta_nada(cliente: TestClient, token: str, motor: Engine) -> None:
    lote = [sobre(cierre_de_ojos(), seq=i) for i in range(1, 4)]
    assert ingerir(cliente, token, lote).json()["stored"] == 3
    assert uno(motor, "select count(*) from outbox where topic = 'sequence_gap'") == 0


def test_el_latido_actualiza_la_salud_del_equipo(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    ingerir(cliente, token, [sobre(latido(), severity="info")])
    assert filas_de(
        motor,
        "select pending_events, storage_free_mb, monitoring_state, battery_pct, "
        "last_seen_at is not null from device_health",
    ) == [(7, 2048, "active", 88, True)]


def test_un_lote_viejo_no_hace_retroceder_el_ultimo_visto(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    """La pregunta que `device_health` contesta es «qué equipos llevan callados demasiado
    tiempo», y un `last_seen_at` que retrocede es un equipo apagado que se ve vivo."""
    ingerir(cliente, token, [sobre(latido(), severity="info", seq=1)])
    with motor.begin() as conexion:
        conexion.execute(text("update device_health set last_seen_at = now() + interval '1 hour'"))
    futuro = uno(motor, "select last_seen_at from device_health")
    ingerir(cliente, token, [sobre(latido(pending_events=0), severity="info", seq=2)])
    assert uno(motor, "select last_seen_at from device_health") == futuro
    assert uno(motor, "select pending_events from device_health") == 0


def test_la_falla_del_equipo_queda_en_la_salud(
    cliente: TestClient, token: str, motor: Engine
) -> None:
    falla = sobre(
        {
            "kind": "device_fault",
            "fault": "camera",
            "detail": "el lente no responde",
            "recoverable": False,
        },
        severity="warning",
    )
    ingerir(cliente, token, [falla])
    assert filas_de(motor, "select last_fault, last_fault_at is not null from device_health") == [
        ("camera", True)
    ]


# ============================================ el endpoint con los permisos de verdad


@pytest.fixture
def motor_de_la_ingesta(motor: Engine, dsn: str) -> Iterator[Engine]:
    """Un motor conectado con el rol `swq_ingesta`, no con el superusuario.

    Todas las pruebas de arriba corren como superusuario, y por eso no dicen nada sobre lo
    unico que realmente separa a este servicio de los demas: sus permisos en Postgres
    (ADR 024). El camino completo del endpoint toca ocho tablas, y basta que a una le falte
    un `insert` o una columna en el `update` para que el lote entero se caiga en
    produccion y en ninguna prueba.

    El usuario de login se crea aca y no en la migracion: una clave en una migracion es una
    clave en el repositorio.
    """
    with motor.begin() as administrador:
        administrador.execute(
            text(f"create role u_ingesta login password '{CLAVE_DE_PRUEBA}' in role {INGESTA}")
        )
    url = make_url(para_sqlalchemy(dsn)).set(username="u_ingesta", password=CLAVE_DE_PRUEBA)
    creado = create_engine(url)
    yield creado
    creado.dispose()
    with motor.begin() as administrador:
        administrador.execute(text("drop role if exists u_ingesta"))


def test_los_permisos_de_la_ingesta_alcanzan_para_el_camino_completo(
    motor: Engine, motor_de_la_ingesta: Engine
) -> None:
    """Un lote que toca todo: turno, viaje, evento, tipo desconocido, outbox, salud y hueco.

    Si esta prueba pasa, el servicio puede trabajar con los permisos con los que se
    despliega. Si falla, falta un permiso, y el error dice cual.
    """
    with motor.begin() as conexion:
        equipo(conexion)
        secreto_del_equipo = enrolar(conexion, EQUIPO)

    app = crear(
        config=para_pruebas(servicio="ingest-api", maximo_de_eventos_por_lote=TOPE_DE_EVENTOS),
        motor=motor_de_la_ingesta,
    )
    with TestClient(app) as cliente:
        emitido = cliente.post(
            "/v1/token", json={"device_id": EQUIPO, "secret": secreto_del_equipo}
        )
        assert emitido.status_code == 200, emitido.text
        token = str(emitido.json()["token"])

        turno, viaje = str(uuid4()), str(uuid4())
        lote: list[dict[str, Any]] = [
            sobre(
                {"kind": "shift_start", "driver_ref": "EMP-4471", "method": "pin"},
                severity="info",
                shift_id=turno,
                seq=1,
            ),
            sobre(
                {"kind": "trip_start", "odometer_km": 120_000.0},
                severity="info",
                shift_id=turno,
                trip_id=viaje,
                seq=2,
            ),
            sobre(cierre_de_ojos(), shift_id=turno, trip_id=viaje, seq=3),
            sobre(latido(), severity="info", seq=4),
            sobre(
                {
                    "kind": "device_fault",
                    "fault": "thermal",
                    "detail": "el aparato se calento",
                    "recoverable": True,
                },
                severity="warning",
                seq=5,
            ),
            sobre(
                {"kind": "shift_end", "reason": "driver_action", "duration_s": 1800},
                severity="info",
                shift_id=turno,
                seq=7,  # el hueco en 6 es a proposito: dispara el aviso al outbox
            ),
            desconocido(seq=8),
        ]
        recibo = ingerir(cliente, token, lote)

    assert recibo.status_code == 200, recibo.text
    cuerpo = recibo.json()
    assert cuerpo["rejected"] == []
    assert cuerpo["stored"] == 6
    assert cuerpo["unknown"] == 1
    assert uno(motor, "select count(*) from outbox where topic = 'event_ingested'") == 6
    assert uno(motor, "select count(*) from outbox where topic = 'sequence_gap'") == 1
    assert uno(motor, "select end_reason from shifts") == "driver_action"
    assert uno(motor, "select last_fault from device_health") == "thermal"
    assert uno(motor, "select count(*) from trips where odometer_start_km is not null") == 1
