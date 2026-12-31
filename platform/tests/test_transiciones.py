"""Lo que una persona le hace a un caso, por HTTP y contra Postgres de verdad.

Las reglas no están en Python sino en seis funciones de la base
([ADR 035](../../docs/adr/035-el-caso-cambia-de-estado-por-una-funcion-no-por-un-update.md)),
así que estas pruebas no comprueban que un `if` esté bien escrito: comprueban que el grafo
de estados sea el que se declaró. Están agrupadas por lo que contestan:

1. **El camino feliz** — tomar, acusar, resolver, cerrar, soltar y anotar, y que cada paso
   deje su fila de auditoría. La respuesta trae el caso como quedó, así que verificarlo no
   necesita una segunda petición.
2. **Lo prohibido** — cerrar sin resolver, acusar el caso de otro, resolver con `expired`,
   asignar a alguien revocado, anotar un caso que no existe. Cada una contra la base.
3. **Los dos clics** — dos asignaciones simultáneas en dos transacciones abiertas a la vez.
   Es la única de todo el repositorio que necesita un hilo, y es la razón de ser del
   `select ... for update`: sin él los dos leerían `assigned_to is null` y los dos
   escribirían.
4. **Los permisos** — las seis, pedidas conectándose como `swq_console`, que es el rol con
   el que esto corre de verdad y el único que tiene `execute`. Que la consola ya no pueda
   mover el caso a mano se prueba en `test_permisos.py`, que es donde vive la política.

Lo que no está acá: que las seis rutas exijan sesión. La dependencia va sobre el enrutador
entero y `test_operadores.py` lo comprueba recorriendo la aplicación ruta por ruta, que es
más fuerte que seis pruebas sueltas porque también cubre la séptima.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Connection, Engine, create_engine, text
from sqlalchemy.engine import make_url

from swq_platform.db.dsn import para_sqlalchemy
from swq_platform.db.permisos import CONSOLA
from swq_platform.ops_api import crear
from swq_platform.shared.configuracion import para_pruebas

from . import filas

QUIEN = filas.OPERADORA
OTRA = "otra_despachadora"
CLAVE_DE_ROL = "prueba"


@pytest.fixture
def cliente(motor: Engine) -> Iterator[TestClient]:
    """La consola con una sesión abierta, que es la única forma de hablarle."""
    app = crear(config=para_pruebas("ops-api"), motor=motor)
    with motor.begin() as conexion:
        token = filas.sesion(conexion, QUIEN)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as abierto:
        yield abierto


def caso(
    motor: Engine,
    *,
    estado: str = "open",
    asignado: str | None = None,
    acusado: bool = False,
    codigo: str | None = None,
) -> UUID:
    """Un caso puesto directamente en el estado que la prueba necesita.

    Escribirlo con un `insert` en vez de llegar ahí por la API es a propósito: una prueba de
    que no se puede cerrar un caso `open` no debería fallar porque se rompió asignar.
    """
    identificador = uuid4()
    ahora = datetime.now(UTC)
    cerrado = estado in ("resolved", "closed", "auto_closed")
    with motor.begin() as conexion:
        if asignado is not None:
            filas.operador(conexion, asignado)
        conexion.execute(
            text(
                "insert into cases (id, opened_at, state, severity, assigned_to, "
                "acknowledged_at, resolved_at, resolution_code, created_at) "
                "values (:i, :o, :e, 'critical', :a, :k, :r, :c, now())"
            ),
            {
                "i": identificador,
                "o": ahora,
                "e": estado,
                "a": asignado,
                "k": ahora if acusado else None,
                "r": ahora if cerrado else None,
                "c": codigo if codigo or not cerrado else "confirmed_true",
            },
        )
    return identificador


def acciones(respuesta: Response) -> list[str]:
    """La auditoría del caso, en orden, como la devolvió la transición."""
    return [linea["action"] for linea in respuesta.json()["activity"]]


def tipo(respuesta: Response) -> str:
    return str(respuesta.json()["type"]).removeprefix("urn:swq:error:")


# ========================================================================= el camino feliz


def test_tomar_un_caso_lo_asigna_y_queda_escrito(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor)
    respuesta = cliente.post(f"/v1/casos/{identificador}/asignacion")
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["state"] == "assigned"
    assert cuerpo["assigned_to"] == QUIEN
    assert acciones(respuesta) == ["assigned"]
    assert cuerpo["activity"][0]["actor"] == QUIEN


def test_el_actor_sale_de_la_sesion_y_no_del_cuerpo(cliente: TestClient, motor: Engine) -> None:
    """Asignarle el caso a otra persona queda a nombre de quien lo asignó, no de quien lo
    recibió: la auditoría contesta «quién hizo esto», no «a quién le tocó»."""
    identificador = caso(motor)
    with motor.begin() as conexion:
        filas.operador(conexion, OTRA)
    respuesta = cliente.post(f"/v1/casos/{identificador}/asignacion", json={"assigned_to": OTRA})
    assert respuesta.status_code == 200
    assert respuesta.json()["assigned_to"] == OTRA
    assert respuesta.json()["activity"][0]["actor"] == QUIEN


def test_el_acuse_para_el_reloj(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor, estado="assigned", asignado=QUIEN)
    respuesta = cliente.post(f"/v1/casos/{identificador}/acuse", json={"note": "le marqué"})
    assert respuesta.status_code == 200
    assert respuesta.json()["state"] == "acknowledged"
    assert respuesta.json()["acknowledged_at"] is not None
    assert respuesta.json()["activity"][0]["note"] == "le marqué"


def test_resolver_pone_el_motivo_y_cerrar_no_lo_toca(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor, estado="acknowledged", asignado=QUIEN, acusado=True)
    resuelto = cliente.post(
        f"/v1/casos/{identificador}/resolucion",
        json={"resolution_code": "confirmed_true", "cause": "venía de un turno doble"},
    )
    assert resuelto.status_code == 200
    assert resuelto.json()["state"] == "resolved"
    assert resuelto.json()["resolution_code"] == "confirmed_true"
    assert resuelto.json()["cause"] == "venía de un turno doble"

    cerrado = cliente.post(f"/v1/casos/{identificador}/cierre")
    assert cerrado.status_code == 200
    assert cerrado.json()["state"] == "closed"
    assert cerrado.json()["resolution_code"] == "confirmed_true"
    assert cerrado.json()["resolved_at"] == resuelto.json()["resolved_at"]
    assert acciones(cerrado) == ["resolved", "closed"]


def test_resolver_un_caso_libre_lo_asigna_a_quien_lo_resolvio(
    cliente: TestClient, motor: Engine
) -> None:
    """Una falsa alarma evidente no merece dos clics."""
    identificador = caso(motor)
    respuesta = cliente.post(
        f"/v1/casos/{identificador}/resolucion", json={"resolution_code": "false_alarm"}
    )
    assert respuesta.status_code == 200
    assert respuesta.json()["assigned_to"] == QUIEN


def test_soltar_devuelve_el_caso_a_la_cola_sin_borrar_el_acuse(
    cliente: TestClient, motor: Engine
) -> None:
    """El `acknowledged_at` intacto es lo que hace que el barrido del ADR 031 no cierre solo
    un caso que alguien sí atendió y devolvió."""
    identificador = caso(motor, estado="acknowledged", asignado=QUIEN, acusado=True)
    respuesta = cliente.request("DELETE", f"/v1/casos/{identificador}/asignacion")
    assert respuesta.status_code == 200
    assert respuesta.json()["state"] == "open"
    assert respuesta.json()["assigned_to"] is None
    assert respuesta.json()["acknowledged_at"] is not None
    assert acciones(respuesta) == ["released"]


def test_cualquiera_puede_soltar_el_caso_de_otro_y_queda_su_nombre(
    cliente: TestClient, motor: Engine
) -> None:
    """Sin supervisores no hay a quién pedirle permiso; lo que se elige es que se vea."""
    identificador = caso(motor, estado="assigned", asignado=OTRA)
    respuesta = cliente.request("DELETE", f"/v1/casos/{identificador}/asignacion")
    assert respuesta.status_code == 200
    assert respuesta.json()["assigned_to"] is None
    assert respuesta.json()["activity"][0]["actor"] == QUIEN


def test_la_nota_no_mueve_el_caso(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor, estado="assigned", asignado=QUIEN)
    respuesta = cliente.post(f"/v1/casos/{identificador}/notas", json={"note": "no contesta"})
    assert respuesta.status_code == 201
    assert respuesta.json()["state"] == "assigned"
    linea = respuesta.json()["activity"][0]
    assert (linea["action"], linea["from_state"], linea["to_state"]) == (
        "note_added",
        "assigned",
        "assigned",
    )


def test_un_caso_cerrado_todavia_se_puede_anotar(cliente: TestClient, motor: Engine) -> None:
    """A propósito: la auditoría es append-only y una nota tardía es información, no una
    corrección."""
    identificador = caso(motor, estado="closed", asignado=QUIEN)
    respuesta = cliente.post(f"/v1/casos/{identificador}/notas", json={"note": "el taller llamó"})
    assert respuesta.status_code == 201
    assert respuesta.json()["state"] == "closed"


# ============================================================================= lo prohibido


def test_no_se_puede_cerrar_un_caso_que_no_se_resolvio(cliente: TestClient, motor: Engine) -> None:
    """Es la mitad de «no se puede cerrar sin motivo» del PLAN.md, y no hay un `if` que lo
    compruebe: a `closed` sólo se llega desde `resolved`."""
    identificador = caso(motor, estado="assigned", asignado=QUIEN)
    respuesta = cliente.post(f"/v1/casos/{identificador}/cierre")
    assert respuesta.status_code == 409
    assert tipo(respuesta) == "transicion-invalida"
    with motor.begin() as conexion:
        assert (
            conexion.execute(
                text("select state from cases where id = :i"), {"i": identificador}
            ).scalar_one()
            == "assigned"
        )


def test_tampoco_uno_ya_cerrado(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor, estado="closed", asignado=QUIEN)
    assert cliente.post(f"/v1/casos/{identificador}/cierre").status_code == 409


def test_resolver_un_caso_cerrado_es_un_409(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor, estado="closed", asignado=QUIEN)
    respuesta = cliente.post(
        f"/v1/casos/{identificador}/resolucion", json={"resolution_code": "duplicate"}
    )
    assert respuesta.status_code == 409
    assert tipo(respuesta) == "transicion-invalida"


def test_acusar_un_caso_que_nadie_tomo_es_un_409(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor)
    respuesta = cliente.post(f"/v1/casos/{identificador}/acuse")
    assert respuesta.status_code == 409
    assert tipo(respuesta) == "transicion-invalida"


def test_acusar_el_caso_de_otro_es_un_409(cliente: TestClient, motor: Engine) -> None:
    """Acusar dice «lo estoy atendiendo yo», y eso no lo puede decir alguien por otro."""
    identificador = caso(motor, estado="assigned", asignado=OTRA)
    respuesta = cliente.post(f"/v1/casos/{identificador}/acuse")
    assert respuesta.status_code == 409
    assert tipo(respuesta) == "caso-de-otro"


def test_resolver_el_caso_de_otro_es_un_409(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor, estado="assigned", asignado=OTRA)
    respuesta = cliente.post(
        f"/v1/casos/{identificador}/resolucion", json={"resolution_code": "false_alarm"}
    )
    assert respuesta.status_code == 409
    assert tipo(respuesta) == "caso-de-otro"


def test_tomar_un_caso_que_ya_tiene_dueno_es_un_409(cliente: TestClient, motor: Engine) -> None:
    """Sin `if_assigned_to` la petición está diciendo «lo vi libre», y no lo estaba."""
    identificador = caso(motor, estado="assigned", asignado=OTRA)
    respuesta = cliente.post(f"/v1/casos/{identificador}/asignacion")
    assert respuesta.status_code == 409
    assert tipo(respuesta) == "caso-de-otro"
    with motor.begin() as conexion:
        assert (
            conexion.execute(
                text("select assigned_to from cases where id = :i"), {"i": identificador}
            ).scalar_one()
            == OTRA
        )


def test_quitarselo_a_alguien_exige_nombrarlo(cliente: TestClient, motor: Engine) -> None:
    """Con el dueño declarado sí se puede, y por eso el campo existe: la pantalla dice lo que
    vio y la base compara. Lo que no se puede es quitárselo sin darse cuenta."""
    identificador = caso(motor, estado="assigned", asignado=OTRA)
    respuesta = cliente.post(f"/v1/casos/{identificador}/asignacion", json={"if_assigned_to": OTRA})
    assert respuesta.status_code == 200
    assert respuesta.json()["assigned_to"] == QUIEN


def test_decir_un_dueno_que_no_es_tambien_es_un_409(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor, estado="assigned", asignado=OTRA)
    respuesta = cliente.post(
        f"/v1/casos/{identificador}/asignacion", json={"if_assigned_to": QUIEN}
    )
    assert respuesta.status_code == 409
    assert tipo(respuesta) == "caso-de-otro"


def test_nadie_escribe_expired_a_mano(cliente: TestClient, motor: Engine) -> None:
    """`expired` es el código del barrido (ADR 031): un cierre humano que dijera «venció»
    sería un cierre humano disfrazado de abandono."""
    identificador = caso(motor, estado="assigned", asignado=QUIEN)
    respuesta = cliente.post(
        f"/v1/casos/{identificador}/resolucion", json={"resolution_code": "expired"}
    )
    assert respuesta.status_code == 422
    assert tipo(respuesta) == "codigo-de-resolucion-invalido"


def test_un_codigo_inventado_no_llega_a_la_base(cliente: TestClient, motor: Engine) -> None:
    identificador = caso(motor, estado="assigned", asignado=QUIEN)
    respuesta = cliente.post(
        f"/v1/casos/{identificador}/resolucion", json={"resolution_code": "porque_si"}
    )
    assert respuesta.status_code == 422


def test_resolver_sin_codigo_es_un_422(cliente: TestClient, motor: Engine) -> None:
    """Acá está la otra mitad de «no se puede cerrar sin motivo»: el código no tiene default."""
    identificador = caso(motor, estado="assigned", asignado=QUIEN)
    assert cliente.post(f"/v1/casos/{identificador}/resolucion", json={}).status_code == 422


def test_asignarle_el_caso_a_alguien_que_no_existe_es_un_422(
    cliente: TestClient, motor: Engine
) -> None:
    """Y es un 422 con un `type` y no un 500 por la llave foránea."""
    identificador = caso(motor)
    respuesta = cliente.post(
        f"/v1/casos/{identificador}/asignacion", json={"assigned_to": "no_trabaja_aqui"}
    )
    assert respuesta.status_code == 422
    assert tipo(respuesta) == "operador-invalido"


def test_asignarle_el_caso_a_alguien_revocado_es_un_422(cliente: TestClient, motor: Engine) -> None:
    """A éste la llave foránea no lo atrapa: la fila existe. Es la razón de que la función
    pregunte por `revoked_at` y no se conforme con el `insert`."""
    identificador = caso(motor)
    with motor.begin() as conexion:
        filas.operador(conexion, OTRA)
        conexion.execute(
            text("update operators set revoked_at = now() where operator_id = :o"), {"o": OTRA}
        )
    respuesta = cliente.post(f"/v1/casos/{identificador}/asignacion", json={"assigned_to": OTRA})
    assert respuesta.status_code == 422
    assert tipo(respuesta) == "operador-invalido"


def test_una_nota_en_blanco_no_se_guarda(cliente: TestClient, motor: Engine) -> None:
    """El endpoint rechaza la vacía y la función rechaza la de puros espacios, que es la que
    pasa la validación de largo."""
    identificador = caso(motor)
    assert cliente.post(f"/v1/casos/{identificador}/notas", json={"note": ""}).status_code == 422
    respuesta = cliente.post(f"/v1/casos/{identificador}/notas", json={"note": "   "})
    assert respuesta.status_code == 422
    assert tipo(respuesta) == "nota-vacia"


@pytest.mark.parametrize(
    ("metodo", "camino", "cuerpo"),
    [
        ("POST", "asignacion", None),
        ("DELETE", "asignacion", None),
        ("POST", "acuse", None),
        ("POST", "resolucion", {"resolution_code": "false_alarm"}),
        ("POST", "cierre", None),
        ("POST", "notas", {"note": "hola"}),
    ],
)
def test_un_caso_que_no_existe_es_un_404(
    cliente: TestClient, metodo: str, camino: str, cuerpo: dict[str, str] | None
) -> None:
    """Las seis, porque un 500 por un `uuid` que no está en la tabla es lo que pasa cuando una
    de ellas se olvida de mirar si el `select` encontró algo."""
    respuesta = cliente.request(metodo, f"/v1/casos/{uuid4()}/{camino}", json=cuerpo)
    assert respuesta.status_code == 404
    assert tipo(respuesta) == "caso-no-existe"


# ============================================================================== los dos clics


def _asignar(conexion: Connection, caso_id: UUID, quien: str) -> str:
    respuesta = conexion.execute(
        text("select swq_asignar_caso(:c, :q, :q, null, null)"), {"c": caso_id, "q": quien}
    ).scalar_one()
    return str(respuesta)


def test_dos_asignaciones_simultaneas_no_dejan_dos_duenos(motor: Engine) -> None:
    """La otra regla del PLAN.md: un caso no puede quedar asignado a dos personas.

    Dos transacciones abiertas a la vez sobre el mismo caso, las dos viéndolo libre. La
    primera toma el bloqueo de fila y no confirma; la segunda se queda esperando en el
    `select ... for update`. Cuando la primera confirma, la segunda lee lo que quedó escrito
    —y no lo que leyó al empezar— y se niega. Sin el bloqueo las dos leerían `null`, las dos
    asignarían, y la última ganaría en silencio.
    """
    identificador = caso(motor)
    with motor.begin() as conexion:
        filas.operador(conexion, QUIEN)
        filas.operador(conexion, OTRA)

    segunda: list[str] = []

    def mientras_tanto() -> None:
        with motor.begin() as conexion:
            segunda.append(_asignar(conexion, identificador, OTRA))

    primera = motor.connect()
    try:
        transaccion = primera.begin()
        assert _asignar(primera, identificador, QUIEN) == "ok"

        hilo = threading.Thread(target=mientras_tanto)
        hilo.start()
        time.sleep(0.3)  # lo suficiente para que el hilo llegue al `for update` y se quede
        assert segunda == [], "la segunda no debería haber terminado con la fila bloqueada"

        transaccion.commit()
        hilo.join(timeout=10)
    finally:
        primera.close()

    assert segunda == ["otro-dueno"]
    with motor.begin() as conexion:
        assert (
            conexion.execute(
                text("select assigned_to from cases where id = :i"), {"i": identificador}
            ).scalar_one()
            == QUIEN
        )
        assert (
            conexion.execute(
                text("select count(*) from case_activities where case_id = :i"),
                {"i": identificador},
            ).scalar_one()
            == 1
        )


# ================================================================================ los permisos


def test_las_seis_funcionan_con_los_grants_de_la_consola(motor: Engine, dsn: str) -> None:
    """La aplicación corre como `swq_console`, que desde el ADR 035 no tiene `update` sobre
    `cases` ni `insert` sobre `case_activities`: lo único que tiene es `execute` sobre estas
    seis. Las demás pruebas de este archivo usan el motor de administración, que puede todo,
    así que si a una función le faltara el `grant execute` pasarían igual y el error saldría
    en producción la primera vez que alguien cierra un caso.
    """
    identificador = caso(motor)
    with motor.begin() as administrador:
        token = filas.sesion(administrador, QUIEN)
        administrador.execute(
            text(f"create role u_{CONSOLA} login password '{CLAVE_DE_ROL}' in role {CONSOLA}")
        )
    url = make_url(para_sqlalchemy(dsn)).set(username=f"u_{CONSOLA}", password=CLAVE_DE_ROL)
    de_la_consola = create_engine(url)
    try:
        app = crear(config=para_pruebas("ops-api"), motor=de_la_consola)
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as consola:
            assert consola.post(f"/v1/casos/{identificador}/asignacion").status_code == 200
            assert consola.post(f"/v1/casos/{identificador}/acuse").status_code == 200
            assert (
                consola.post(f"/v1/casos/{identificador}/notas", json={"note": "ya"}).status_code
                == 201
            )
            assert (
                consola.request("DELETE", f"/v1/casos/{identificador}/asignacion").status_code
                == 200
            )
            assert (
                consola.post(
                    f"/v1/casos/{identificador}/resolucion",
                    json={"resolution_code": "false_alarm"},
                ).status_code
                == 200
            )
            ultima = consola.post(f"/v1/casos/{identificador}/cierre")
            assert ultima.status_code == 200
            assert acciones(ultima) == [
                "assigned",
                "acknowledged",
                "note_added",
                "released",
                "resolved",
                "closed",
            ]
    finally:
        de_la_consola.dispose()
        with motor.begin() as administrador:
            administrador.execute(text(f"drop role if exists u_{CONSOLA}"))
