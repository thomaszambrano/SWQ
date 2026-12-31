"""La cola de casos, por HTTP y contra Postgres de verdad.

Igual que la ingesta, sin dobles: casi todo lo que esta ruta tiene que garantizar es una
propiedad del `order by` y de la comparación de filas que pagina, y eso no se prueba con un
repositorio simulado — se prueba pidiendo las páginas y comparando lo que salió.

Están agrupadas por la pregunta que contestan:

1. **El orden** — que la severidad mande sobre el plazo, y que un caso sin plazo no se
   cuele adelante.
2. **La paginación** — que recorrer la cola de a dos no repita ni se salte nada, y que un
   cursor que no salió de acá se rechace.
3. **Los filtros** — qué deja afuera el que no se pide.
4. **El detalle** — la evidencia y la auditoría del caso, y qué pasa con uno que no existe.
5. **Los permisos** — que la consulta alcance con los grants de `swq_console`, que es el
   rol con el que esto corre de verdad.

Todas piden con una sesión abierta, porque desde el ADR 034 no hay otra forma de pedir. Lo
que pasa en la puerta —contraseñas, bloqueos, sesiones vencidas— se prueba en
`test_operadores.py`; acá la sesión es un prerrequisito y no el tema.
"""

from __future__ import annotations

import base64
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url

from swq_platform.db.dsn import para_sqlalchemy
from swq_platform.db.permisos import CONSOLA
from swq_platform.ops_api import crear
from swq_platform.shared.configuracion import Entorno, para_pruebas

from . import filas

AHORA = datetime.now(UTC)
"""El ancla de la que cuelgan todos los plazos de este archivo.

Del reloj de verdad y no una fecha escrita, porque `overdue` lo decide el `now()` de
Postgres: con un ancla fija en diciembre de 2026, «vence en una hora» sería pasado o futuro
según cuándo se corra la prueba. Un solo instante capturado una vez, y todos los plazos
relativos a él, es lo que hace que comparar el orden de tres casos entre sí sea exacto —tres
`now() + interval` evaluados en tres `insert` distintos no lo son—.
"""
CLAVE_DE_PRUEBA = "prueba"


@pytest.fixture
def cliente(motor: Engine) -> Iterator[TestClient]:
    """La consola con una sesión abierta, que es la única forma de hablarle."""
    app = crear(config=para_pruebas("ops-api"), motor=motor)
    with motor.begin() as conexion:
        token = filas.sesion(conexion)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as abierto:
        yield abierto


def caso(
    motor: Engine,
    *,
    severidad: str = "critical",
    vence_en: timedelta | None = timedelta(hours=1),
    estado: str = "open",
    turno: UUID | None = None,
    asignado: str | None = None,
) -> UUID:
    """Un caso con el plazo puesto en relación a `AHORA`."""
    identificador = uuid4()
    cerrado = estado in ("resolved", "closed", "auto_closed")
    with motor.begin() as conexion:
        if asignado is not None:
            filas.operador(conexion, asignado)
        conexion.execute(
            text(
                "insert into cases (id, opened_at, state, severity, shift_id, assigned_to, "
                "sla_due_at, resolved_at, resolution_code, created_at) "
                "values (:i, :o, :e, :s, :t, :a, :v, :r, :c, now())"
            ),
            {
                "i": identificador,
                "o": AHORA - timedelta(hours=2),
                "e": estado,
                "s": severidad,
                "t": turno,
                "a": asignado,
                "v": None if vence_en is None else AHORA + vence_en,
                "r": AHORA if cerrado else None,
                "c": "confirmed_true" if cerrado else None,
            },
        )
    return identificador


def ids(respuesta: Any) -> list[str]:
    return [uno["id"] for uno in respuesta.json()["cases"]]


# ------------------------------------------------------------------------------ el orden


def test_la_cola_vacia_no_trae_casos_ni_cursor(cliente: TestClient) -> None:
    respuesta = cliente.get("/v1/casos")
    assert respuesta.status_code == 200
    assert respuesta.json() == {"cases": [], "next": None}


def test_la_severidad_manda_sobre_el_plazo(cliente: TestClient, motor: Engine) -> None:
    """Un `info` vencido hace dos horas no va arriba de un `critical` que vence en cuatro
    minutos. El plazo es una promesa nuestra; la severidad es lo que le puede pasar a
    alguien."""
    leve = caso(motor, severidad="info", vence_en=-timedelta(hours=2))
    medio = caso(motor, severidad="warning", vence_en=-timedelta(hours=1))
    grave = caso(motor, severidad="critical", vence_en=timedelta(minutes=4))

    assert ids(cliente.get("/v1/casos")) == [str(grave), str(medio), str(leve)]


def test_dentro_de_una_severidad_manda_el_plazo(cliente: TestClient, motor: Engine) -> None:
    tarde = caso(motor, vence_en=timedelta(hours=3))
    pronto = caso(motor, vence_en=timedelta(minutes=10))

    assert ids(cliente.get("/v1/casos")) == [str(pronto), str(tarde)]


def test_un_caso_sin_plazo_va_al_final_de_su_severidad(cliente: TestClient, motor: Engine) -> None:
    """Sin plazo no es «urgentísimo»: es «nadie le puso plazo».

    El `coalesce(..., 'infinity')` que lo pone al final no es sólo cosmético: es lo que
    permite que la llave de paginación compare filas sin nulos adentro (ADR 032)."""
    sin_plazo = caso(motor, vence_en=None)
    con_plazo = caso(motor, vence_en=timedelta(hours=5))
    otra_severidad = caso(motor, severidad="warning", vence_en=timedelta(minutes=1))

    assert ids(cliente.get("/v1/casos")) == [
        str(con_plazo),
        str(sin_plazo),
        str(otra_severidad),
    ]


def test_el_vencido_viaja_como_bandera(cliente: TestClient, motor: Engine) -> None:
    caso(motor, vence_en=-timedelta(minutes=1))
    caso(motor, severidad="warning", vence_en=timedelta(hours=1))
    caso(motor, severidad="info", vence_en=None)

    assert [uno["overdue"] for uno in cliente.get("/v1/casos").json()["cases"]] == [
        True,
        False,
        False,
    ]


def test_la_cola_trae_a_quien_llamar(cliente: TestClient, motor: Engine) -> None:
    """Sin esto, cada caso de la cola cuesta dos peticiones: una para verlo y otra para
    saber a quién marcarle."""
    with motor.begin() as conexion:
        conexion.execute(
            text("insert into vehicles (id, plate, created_at) values (:i, 'ABC123', now())"),
            {"i": (vehiculo := uuid4())},
        )
        conexion.execute(
            text("insert into devices (device_id, vehicle_id, created_at) values (:d, :v, now())"),
            {"d": filas.EQUIPO, "v": vehiculo},
        )
        conexion.execute(
            text(
                "insert into drivers (id, external_ref, name, created_at) "
                "values (:i, 'CC-9', 'Ana Ruiz', now())"
            ),
            {"i": (conductor := uuid4())},
        )
        turno = filas.turno(conexion, driver_id=conductor)
    caso(motor, turno=turno)

    uno = cliente.get("/v1/casos").json()["cases"][0]
    assert (uno["device_id"], uno["plate"], uno["driver_name"]) == (
        filas.EQUIPO,
        "ABC123",
        "Ana Ruiz",
    )


def test_un_caso_sin_turno_igual_sale_en_la_cola(cliente: TestClient, motor: Engine) -> None:
    """Las uniones son `left` por esto: con `inner join`, un caso abierto por un evento sin
    `shift_id` desaparecería de la pantalla en vez de salir con los campos en nulo."""
    solo = caso(motor, turno=None)

    uno = cliente.get("/v1/casos").json()["cases"][0]
    assert uno["id"] == str(solo)
    assert (uno["device_id"], uno["plate"], uno["driver_name"]) == (None, None, None)


def test_la_cola_cuenta_los_eventos_del_caso(cliente: TestClient, motor: Engine) -> None:
    abierto = caso(motor)
    with motor.begin() as conexion:
        filas.equipo(conexion)
        for numero in (1, 2, 3):
            evento = filas.evento(conexion, seq=numero)
            conexion.execute(
                text("insert into case_events (case_id, event_id) values (:c, :e)"),
                {"c": abierto, "e": evento},
            )

    assert cliente.get("/v1/casos").json()["cases"][0]["event_count"] == 3


# ------------------------------------------------------------------------ la paginación


def test_recorrer_la_cola_de_a_dos_no_repite_ni_se_salta_nada(
    cliente: TestClient, motor: Engine
) -> None:
    esperados = [
        str(caso(motor, severidad="critical", vence_en=timedelta(minutes=10))),
        str(caso(motor, severidad="critical", vence_en=timedelta(minutes=20))),
        str(caso(motor, severidad="warning", vence_en=timedelta(minutes=5))),
        str(caso(motor, severidad="warning", vence_en=None)),
        str(caso(motor, severidad="info", vence_en=timedelta(hours=1))),
    ]

    vistos: list[str] = []
    cursor: str | None = None
    for _ in range(4):
        parametros = {"limite": 2} | ({"desde": cursor} if cursor else {})
        respuesta = cliente.get("/v1/casos", params=parametros)
        assert respuesta.status_code == 200
        vistos += ids(respuesta)
        cursor = respuesta.json()["next"]
        if cursor is None:
            break

    assert vistos == esperados
    assert cursor is None


def test_la_ultima_pagina_llena_deja_un_cursor_que_no_trae_nada(
    cliente: TestClient, motor: Engine
) -> None:
    """Es el precio declarado de no gastar una consulta por página en averiguar si hay
    más: una página exactamente llena no sabe que era la última."""
    caso(motor)
    caso(motor, severidad="warning")

    primera = cliente.get("/v1/casos", params={"limite": 2}).json()
    assert primera["next"] is not None
    segunda = cliente.get("/v1/casos", params={"limite": 2, "desde": primera["next"]}).json()
    assert segunda == {"cases": [], "next": None}


def test_el_cursor_sobrevive_a_un_caso_nuevo_mas_grave(cliente: TestClient, motor: Engine) -> None:
    """Lo que el `offset` no puede hacer. Con `offset=1`, el caso crítico que entró entre
    las dos páginas empuja todo un lugar y la segunda página repite el primero."""
    primero = caso(motor, severidad="warning", vence_en=timedelta(minutes=10))
    segundo = caso(motor, severidad="warning", vence_en=timedelta(minutes=20))

    primera = cliente.get("/v1/casos", params={"limite": 1})
    assert ids(primera) == [str(primero)]

    caso(motor, severidad="critical", vence_en=timedelta(minutes=1))

    cursor = primera.json()["next"]
    assert ids(cliente.get("/v1/casos", params={"limite": 1, "desde": cursor})) == [str(segundo)]


def cifrado(texto: str) -> str:
    """Un cursor armado a mano, para probar lo que pasa cuando no salió de la API."""
    return base64.urlsafe_b64encode(texto.encode()).decode().rstrip("=")


@pytest.mark.parametrize(
    "cursor",
    [
        "no-es-base64-*",
        cifrado("abc"),
        cifrado("1|2|3"),
        cifrado(f"9|{AHORA.isoformat()}|{uuid4()}"),
        cifrado(f"0|{AHORA.isoformat()}|no-soy-un-uuid"),
    ],
    ids=[
        "no-es-base64",
        "un-solo-campo",
        "fecha-que-no-es-fecha",
        "rango-fuera-de-escala",
        "caso-que-no-es-uuid",
    ],
)
def test_un_cursor_que_no_salio_de_aca_se_rechaza(cliente: TestClient, cursor: str) -> None:
    """Con 400 y no ignorándolo: un cursor tratado como «desde el principio» hace que la
    consola repita la primera página para siempre sin que nadie vea un error."""
    respuesta = cliente.get("/v1/casos", params={"desde": cursor})
    assert respuesta.status_code == 400
    assert respuesta.json()["type"] == "urn:swq:error:cursor-invalido"


@pytest.mark.parametrize("limite", [0, -1, 201])
def test_un_limite_fuera_de_rango_se_rechaza(cliente: TestClient, limite: int) -> None:
    assert cliente.get("/v1/casos", params={"limite": limite}).status_code == 422


# ------------------------------------------------------------------------- los filtros


def test_por_omision_la_cola_es_lo_que_falta_por_atender(
    cliente: TestClient, motor: Engine
) -> None:
    abierto = caso(motor)
    caso(motor, estado="resolved")
    caso(motor, estado="auto_closed")

    assert ids(cliente.get("/v1/casos")) == [str(abierto)]


def test_el_filtro_de_estado_reemplaza_al_de_omision(cliente: TestClient, motor: Engine) -> None:
    caso(motor)
    cerrado = caso(motor, estado="closed")

    assert ids(cliente.get("/v1/casos", params={"estado": "closed"})) == [str(cerrado)]


def test_el_estado_admite_varios(cliente: TestClient, motor: Engine) -> None:
    abierto = caso(motor)
    cerrado = caso(motor, severidad="warning", estado="closed")
    caso(motor, severidad="info", estado="resolved")

    assert ids(cliente.get("/v1/casos", params=[("estado", "open"), ("estado", "closed")])) == [
        str(abierto),
        str(cerrado),
    ]


def test_un_estado_que_no_existe_se_rechaza(cliente: TestClient) -> None:
    assert cliente.get("/v1/casos", params={"estado": "pendiente"}).status_code == 422


def test_el_filtro_de_severidad(cliente: TestClient, motor: Engine) -> None:
    grave = caso(motor, severidad="critical")
    caso(motor, severidad="warning")

    assert ids(cliente.get("/v1/casos", params={"severidad": "critical"})) == [str(grave)]


def test_el_filtro_de_vencidos_va_en_los_dos_sentidos(cliente: TestClient, motor: Engine) -> None:
    vencido = caso(motor, vence_en=-timedelta(minutes=1))
    a_tiempo = caso(motor, severidad="warning", vence_en=timedelta(hours=1))
    sin_plazo = caso(motor, severidad="info", vence_en=None)

    assert ids(cliente.get("/v1/casos", params={"vencidos": "true"})) == [str(vencido)]
    assert ids(cliente.get("/v1/casos", params={"vencidos": "false"})) == [
        str(a_tiempo),
        str(sin_plazo),
    ]


def test_el_filtro_de_equipo(cliente: TestClient, motor: Engine) -> None:
    otro = "dev_fedcba9876543210"
    with motor.begin() as conexion:
        filas.equipo(conexion)
        filas.equipo(conexion, otro)
        mio = filas.turno(conexion)
        ajeno = filas.turno(conexion, device_id=otro)
    del_equipo = caso(motor, turno=mio)
    caso(motor, severidad="warning", turno=ajeno)

    assert ids(cliente.get("/v1/casos", params={"equipo": filas.EQUIPO})) == [str(del_equipo)]


# -------------------------------------------------------------------------- el detalle


def test_el_detalle_trae_la_evidencia_y_la_auditoria(cliente: TestClient, motor: Engine) -> None:
    abierto = caso(motor)
    with motor.begin() as conexion:
        filas.equipo(conexion)
        evento = filas.evento(conexion, seq=7, occurred_at="2026-12-25T17:30:00+00:00")
        conexion.execute(
            text("insert into case_events (case_id, event_id) values (:c, :e)"),
            {"c": abierto, "e": evento},
        )
        conexion.execute(
            text(
                "insert into case_activities (case_id, actor, action, from_state, to_state) "
                "values (:c, null, 'opened', null, 'open')"
            ),
            {"c": abierto},
        )

    cuerpo = cliente.get(f"/v1/casos/{abierto}").json()
    assert cuerpo["id"] == str(abierto)
    assert [uno["seq"] for uno in cuerpo["events"]] == [7]
    assert cuerpo["events"][0]["payload"]["closure_ms"] == 1200
    assert [una["action"] for una in cuerpo["activity"]] == ["opened"]
    assert cuerpo["activity"][0]["actor"] is None


def test_el_detalle_de_un_caso_sin_nada_trae_listas_vacias(
    cliente: TestClient, motor: Engine
) -> None:
    solo = caso(motor)

    cuerpo = cliente.get(f"/v1/casos/{solo}").json()
    assert (cuerpo["events"], cuerpo["activity"]) == ([], [])


def test_el_detalle_trae_el_cierre(cliente: TestClient, motor: Engine) -> None:
    """Los cuatro campos que la cola no manda: para trabajar la cola no hacen falta, y
    `notes` es texto libre que no tiene por qué viajar cincuenta veces por pantalla."""
    cerrado = caso(motor, estado="closed")

    cuerpo = cliente.get(f"/v1/casos/{cerrado}").json()
    assert cuerpo["resolution_code"] == "confirmed_true"
    assert cuerpo["resolved_at"] is not None


def test_un_caso_que_no_existe_es_un_404_con_su_tipo(cliente: TestClient) -> None:
    respuesta = cliente.get(f"/v1/casos/{uuid4()}")
    assert respuesta.status_code == 404
    assert respuesta.json()["type"] == "urn:swq:error:caso-no-existe"


def test_un_identificador_que_no_es_uuid_no_llega_a_la_base(cliente: TestClient) -> None:
    assert cliente.get("/v1/casos/no-soy-un-uuid").status_code == 422


# ------------------------------------------------------------------------- los permisos


def test_la_cola_funciona_con_los_grants_de_la_consola(motor: Engine, dsn: str) -> None:
    """La aplicación corre como `swq_console`, no como superusuario.

    Las demás pruebas de este archivo usan el motor de administración, que puede todo: si la
    consulta tocara una tabla que la consola no tiene concedida —`device_credentials`, por
    ejemplo, que está aparte justamente por eso— pasarían igual y el error saldría en
    producción. Ésta se conecta como el rol de verdad.
    """
    caso(motor)
    with motor.begin() as administrador:
        token = filas.sesion(administrador)
        administrador.execute(
            text(f"create role u_{CONSOLA} login password '{CLAVE_DE_PRUEBA}' in role {CONSOLA}")
        )
    url = make_url(para_sqlalchemy(dsn)).set(username=f"u_{CONSOLA}", password=CLAVE_DE_PRUEBA)
    de_la_consola = create_engine(url)
    try:
        app = crear(config=para_pruebas("ops-api"), motor=de_la_consola)
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as cliente:
            respuesta = cliente.get("/v1/casos")
            assert respuesta.status_code == 200
            assert len(respuesta.json()["cases"]) == 1
    finally:
        de_la_consola.dispose()
        with motor.begin() as administrador:
            administrador.execute(text(f"drop role if exists u_{CONSOLA}"))


# ------------------------------------------------------------------------- la puerta


def test_la_cola_sin_sesion_es_un_401(motor: Engine) -> None:
    """Sin cabecera no se llega a la base. Es lo que entre el ADR 033 y el 034 no existía y
    por lo que esta aplicación se negaba a arrancar en producción."""
    app = crear(config=para_pruebas("ops-api"), motor=motor)
    with TestClient(app) as sin_sesion:
        respuesta = sin_sesion.get("/v1/casos")
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:sin-sesion"


def test_el_detalle_sin_sesion_tambien(motor: Engine) -> None:
    """La dependencia va sobre el enrutador entero, así que no hay un endpoint de casos que
    se haya quedado afuera. Esto lo comprueba sobre el segundo, y `test_operadores.py` lo
    comprueba sobre todos recorriendo la aplicación."""
    app = crear(config=para_pruebas("ops-api"), motor=motor)
    with TestClient(app) as sin_sesion:
        respuesta = sin_sesion.get(f"/v1/casos/{uuid4()}")
    assert respuesta.status_code == 401


def test_arranca_en_todos_los_entornos(motor: Engine) -> None:
    """Producción incluida, desde el ADR 034. La guarda del ADR 033 era explícitamente
    temporal: existía porque no había autenticación, y ya hay."""
    for entorno in (Entorno.DESARROLLO, Entorno.PRUEBAS, Entorno.PRODUCCION):
        app = crear(config=para_pruebas("ops-api", entorno=entorno), motor=motor)
        with TestClient(app) as cliente:
            assert cliente.get("/salud").json()["servicio"] == "ops-api"
