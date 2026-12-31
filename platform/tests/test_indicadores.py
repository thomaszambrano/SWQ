"""Los tres números del MVP, por HTTP y contra Postgres de verdad.

Lo que hay que garantizar acá no es que las divisiones estén bien hechas —eso se ve leyendo—
sino las cuatro cosas que un indicador mal construido hace y nadie nota:

1. **Que tapar la cámara no mejore la cifra.** Es el modo de falla que el ADR 016 nombra, y
   la prueba es aritmética: dos flotas con los mismos eventos y los mismos kilómetros
   recorridos, una mirando la mitad del tiempo, tienen que salir con tasas distintas y con
   coberturas distintas.
2. **Que la falta de dato se vea como falta de dato.** Sin kilómetros monitoreados la tasa es
   `null` y no cero, y sin viajes cerrados la cobertura es `null` y no 0%. Un cero ahí se lee
   como «no pasó nada» cuando lo que pasa es que no se midió.
3. **Que el tiempo de respuesta no se promedie**, y que un caso que nadie atendió no entre
   como un cero rapidísimo sino en su propia columna.
4. **Que la tasa de confirmación sólo mire veredictos.** Un caso cerrado por el barrido no es
   una opinión sobre el detector.

Y una de forma: que numerador y denominador salgan del mismo conjunto de turnos (ADR 036),
que se comprueba con un turno que empieza antes de la ventana y tiene sus eventos adentro.
"""

from __future__ import annotations

import itertools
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
from swq_platform.shared.configuracion import para_pruebas

from . import filas

ANCLA = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
"""Cuando empieza el turno de `filas`. Las ventanas de estas pruebas cuelgan de acá y no del
reloj, porque lo que se está midiendo es qué turnos entran y cuáles no."""

VENTANA = {"desde": "2026-12-01T00:00:00Z", "hasta": "2026-12-10T00:00:00Z"}
CLAVE_DE_ROL = "prueba"

_SECUENCIA = itertools.count(1)
"""`(device_id, seq)` es único, así que dos turnos del mismo equipo no pueden repetirla."""


@pytest.fixture
def cliente(motor: Engine) -> Iterator[TestClient]:
    app = crear(config=para_pruebas("ops-api"), motor=motor)
    with motor.begin() as conexion:
        token = filas.sesion(conexion)
    with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as abierto:
        yield abierto


def pedir(cliente: TestClient, **extra: Any) -> dict[str, Any]:
    respuesta = cliente.get("/v1/indicadores", params=VENTANA | extra)
    assert respuesta.status_code == 200, respuesta.text
    cuerpo: dict[str, Any] = respuesta.json()
    return cuerpo


def turno_con(
    motor: Engine,
    *,
    device_id: str = filas.EQUIPO,
    driver_id: UUID | None = None,
    empieza: datetime = ANCLA,
    recorrido: float | None = 100.0,
    monitoreado: float | None = 100.0,
    cerrado: bool = True,
    somnolencia: int = 0,
    distraccion: int = 0,
    observabilidad: int = 0,
) -> UUID:
    """Un turno con su viaje y sus eventos, que es la unidad de todo esto."""
    with motor.begin() as conexion:
        conexion.execute(
            text(
                "insert into devices (device_id, created_at)"
                " values (:d, now()) on conflict do nothing"
            ),
            {"d": device_id},
        )
        identificador = uuid4()
        conexion.execute(
            text(
                "insert into shifts (id, device_id, driver_id, started_at, created_at) "
                "values (:i, :d, :c, :t, now())"
            ),
            {"i": identificador, "d": device_id, "c": driver_id, "t": empieza},
        )
        filas.viaje(
            conexion,
            identificador,
            distance_km=recorrido,
            monitored_distance_km=monitoreado,
            started_at=empieza,
            ended_at=empieza + timedelta(hours=4) if cerrado else None,
        )
        for familia, tipo, cuantos in (
            ("drowsiness", "prolonged_eye_closure", somnolencia),
            ("distraction", "gaze_off_road", distraccion),
            ("observability", "monitoring_state_changed", observabilidad),
        ):
            for _ in range(cuantos):
                seq = next(_SECUENCIA)
                filas.evento(
                    conexion,
                    device_id=device_id,
                    seq=seq,
                    kind=tipo,
                    family=familia,
                    shift_id=identificador,
                    occurred_at=empieza + timedelta(minutes=seq),
                    payload=_payload(tipo),
                )
    return identificador


def _payload(tipo: str) -> dict[str, Any]:
    if tipo == "prolonged_eye_closure":
        return filas.cierre_de_ojos()
    if tipo == "gaze_off_road":
        return {
            "kind": "gaze_off_road",
            "duration_ms": 3000,
            "direction": "down",
            "confidence": 0.8,
            "monitoring_quality": "good",
        }
    return {
        "kind": "monitoring_state_changed",
        "state": "blocked",
        "reason": "camera_obstructed",
    }


def caso_en(
    motor: Engine,
    shift_id: UUID,
    *,
    abierto: datetime = ANCLA,
    acuse_s: int | None = None,
    estado: str = "open",
    codigo: str | None = None,
) -> UUID:
    identificador = uuid4()
    resuelto = codigo is not None or estado in ("resolved", "closed", "auto_closed")
    with motor.begin() as conexion:
        conexion.execute(
            text(
                "insert into cases (id, opened_at, state, severity, shift_id, acknowledged_at, "
                "resolved_at, resolution_code, created_at) "
                "values (:i, :o, :e, 'critical', :s, :k, :r, :c, now())"
            ),
            {
                "i": identificador,
                "o": abierto,
                "e": estado,
                "s": shift_id,
                "k": None if acuse_s is None else abierto + timedelta(seconds=acuse_s),
                "r": abierto + timedelta(hours=1) if resuelto else None,
                "c": codigo,
            },
        )
    return identificador


# ============================================================ la métrica principal y su cobertura


def test_la_flota_sale_en_una_fila(cliente: TestClient, motor: Engine) -> None:
    turno_con(motor, somnolencia=3, distraccion=1, observabilidad=5)
    cuerpo = pedir(cliente)
    assert cuerpo["group_by"] == "flota"
    assert cuerpo["window"]["start"].startswith("2026-12-01")
    assert len(cuerpo["rows"]) == 1
    fila = cuerpo["rows"][0]
    assert fila["key"] == "flota"
    assert fila["monitoring"] == {
        "shifts": 1,
        "distance_km": 100.0,
        "monitored_km": 100.0,
        "coverage": 1.0,
    }
    assert fila["detection"] == {
        "incidents": 4,
        "drowsiness": 3,
        "distraction": 1,
        "per_1000km": 40.0,
    }


def test_la_observabilidad_no_es_un_incidente(cliente: TestClient, motor: Engine) -> None:
    """Si un `camera_obstructed` contara, tapar la cámara **subiría** la cifra, que es justo
    lo que el ADR 016 vino a cerrar."""
    turno_con(motor, observabilidad=9)
    fila = pedir(cliente)["rows"][0]
    assert fila["detection"]["incidents"] == 0
    assert fila["detection"]["per_1000km"] == 0.0


def test_tapar_la_camara_no_mejora_la_cifra(cliente: TestClient, motor: Engine) -> None:
    """Los mismos cuatro eventos y los mismos 100 km recorridos, pero mirando la mitad del
    tiempo: la tasa se duplica y la cobertura lo dice."""
    turno_con(motor, somnolencia=4, recorrido=100.0, monitoreado=50.0)
    fila = pedir(cliente)["rows"][0]
    assert fila["monitoring"]["coverage"] == 0.5
    assert fila["detection"]["per_1000km"] == 80.0


def test_sin_kilometros_monitoreados_la_tasa_es_nula(cliente: TestClient, motor: Engine) -> None:
    """Cero monitoreado con cien recorridos es cobertura 0% —que es un dato— y tasa `null`,
    que es la respuesta honesta: no hay con qué dividir."""
    turno_con(motor, somnolencia=2, recorrido=100.0, monitoreado=0.0)
    fila = pedir(cliente)["rows"][0]
    assert fila["monitoring"]["coverage"] == 0.0
    assert fila["detection"]["per_1000km"] is None
    assert fila["detection"]["incidents"] == 2


def test_un_turno_sin_viajes_cerrados_no_tiene_cobertura(
    cliente: TestClient, motor: Engine
) -> None:
    """Y la cobertura es `null`, no 0%: el viaje en curso todavía no reportó sus kilómetros."""
    turno_con(motor, somnolencia=1, cerrado=False)
    fila = pedir(cliente)["rows"][0]
    assert fila["monitoring"] == {
        "shifts": 1,
        "distance_km": 0.0,
        "monitored_km": 0.0,
        "coverage": None,
    }
    assert fila["detection"]["per_1000km"] is None


def test_sin_turnos_no_hay_filas(cliente: TestClient) -> None:
    """Una fila de ceros diría «la flota anduvo y no pasó nada»."""
    assert pedir(cliente)["rows"] == []


# ===================================================================== la ventana y el agrupamiento


def test_la_ventana_elige_turnos_por_cuando_empezaron(cliente: TestClient, motor: Engine) -> None:
    """El turno empezó antes de la ventana y sus eventos caen adentro. Queda afuera entero:
    si entrara por sus eventos y no por sus kilómetros, la razón compararía dos poblaciones
    distintas, que es el error que el ADR 036 evita."""
    turno_con(motor, empieza=datetime(2026, 11, 28, 22, 0, tzinfo=UTC), somnolencia=3)
    assert pedir(cliente)["rows"] == []


def test_agrupar_por_conductor_separa_y_etiqueta(cliente: TestClient, motor: Engine) -> None:
    with motor.begin() as conexion:
        una = filas.conductor(conexion, "CC-1")
        otra = filas.conductor(conexion, "CC-2")
        conexion.execute(text("update drivers set name = 'Primera' where id = :i"), {"i": una})
        conexion.execute(text("update drivers set name = 'Segunda' where id = :i"), {"i": otra})
    turno_con(motor, driver_id=una, somnolencia=4, monitoreado=100.0)
    turno_con(motor, driver_id=otra, somnolencia=1, monitoreado=200.0, recorrido=200.0)

    filas_de = {fila["key"]: fila for fila in pedir(cliente, agrupar="conductor")["rows"]}
    assert set(filas_de) == {str(una), str(otra)}
    assert filas_de[str(una)]["label"] == "Primera"
    assert filas_de[str(una)]["detection"]["per_1000km"] == 40.0
    assert filas_de[str(otra)]["detection"]["per_1000km"] == 5.0


def test_un_turno_sin_conductor_se_agrupa_aparte(cliente: TestClient, motor: Engine) -> None:
    """No se esconde dentro de la flota: un turno sin conductor identificado es un problema de
    datos maestros, y es el dato que dice que hay que arreglarlo."""
    turno_con(motor, somnolencia=1)
    fila = pedir(cliente, agrupar="conductor")["rows"][0]
    assert fila["key"] == "sin-conductor"
    assert fila["label"] is None


def test_agrupar_por_equipo_trae_la_placa(cliente: TestClient, motor: Engine) -> None:
    with motor.begin() as conexion:
        vehiculo = uuid4()
        conexion.execute(
            text("insert into vehicles (id, plate, created_at) values (:i, 'ABC123', now())"),
            {"i": vehiculo},
        )
        filas.equipo(conexion, "dev_00000000000000a1")
        conexion.execute(
            text("update devices set vehicle_id = :v where device_id = :d"),
            {"v": vehiculo, "d": "dev_00000000000000a1"},
        )
    turno_con(motor, device_id="dev_00000000000000a1", somnolencia=2)
    fila = pedir(cliente, agrupar="equipo")["rows"][0]
    assert fila["key"] == "dev_00000000000000a1"
    assert fila["label"] == "ABC123"


def test_el_filtro_por_equipo_deja_afuera_a_los_demas(cliente: TestClient, motor: Engine) -> None:
    turno_con(motor, somnolencia=5)
    with motor.begin() as conexion:
        filas.equipo(conexion, "dev_00000000000000a2")
    turno_con(motor, device_id="dev_00000000000000a2", somnolencia=1)
    fila = pedir(cliente, equipo="dev_00000000000000a2")["rows"][0]
    assert fila["detection"]["incidents"] == 1


@pytest.mark.parametrize(
    ("desde", "hasta"),
    [
        ("2026-12-10T00:00:00Z", "2026-12-01T00:00:00Z"),
        ("2026-12-01T00:00:00Z", "2026-12-01T00:00:00Z"),
        ("2020-01-01T00:00:00Z", "2026-12-01T00:00:00Z"),
    ],
)
def test_una_ventana_que_no_se_puede_calcular_es_un_422(
    cliente: TestClient, desde: str, hasta: str
) -> None:
    """Al revés, vacía, o de seis años. La última no es una regla de la base sino de la
    pantalla: pedir eso en una petición sincrónica es un `timeout` disfrazado de reporte."""
    respuesta = cliente.get("/v1/indicadores", params={"desde": desde, "hasta": hasta})
    assert respuesta.status_code == 422
    assert respuesta.json()["type"] == "urn:swq:error:ventana-invalida"


@pytest.mark.parametrize(
    "parametros",
    [
        {"desde": "2026-12-01T00:00"},
        {"hasta": "2026-12-10T00:00"},
        {"desde": "2026-12-01T00:00", "hasta": "2026-12-10T00:00"},
    ],
)
def test_un_instante_sin_zona_es_un_422_y_no_un_500(
    cliente: TestClient, parametros: dict[str, str]
) -> None:
    """Pydantic acepta un instante ingenuo, y mezclarlo con el `now(UTC)` del otro extremo
    reventaba con un `TypeError`: un 500 por un parámetro de URL. Ponerle UTC a la fuerza
    sería peor, porque acá son las cinco de la tarde cuando en UTC son las diez de la noche:
    la ventana saldría corrida cinco horas y la pantalla no tendría cómo notarlo."""
    respuesta = cliente.get("/v1/indicadores", params=parametros)
    assert respuesta.status_code == 422
    assert respuesta.json()["type"] == "urn:swq:error:ventana-invalida"
    assert "zona" in respuesta.json()["detail"]


def test_sin_fechas_la_ventana_son_los_ultimos_siete_dias(cliente: TestClient) -> None:
    respuesta = cliente.get("/v1/indicadores")
    assert respuesta.status_code == 200
    ventana = respuesta.json()["window"]
    inicio = datetime.fromisoformat(ventana["start"])
    fin = datetime.fromisoformat(ventana["end"])
    assert timedelta(days=6, hours=23) < fin - inicio < timedelta(days=7, hours=1)


# ================================================================== el tiempo de respuesta


def test_el_tiempo_de_respuesta_va_en_percentiles(cliente: TestClient, motor: Engine) -> None:
    """Un promedio sobre 10 s, 60 s y 600 s dice 223 s, que no le pasó a nadie."""
    turno = turno_con(motor)
    for segundos in (10, 60, 600):
        caso_en(motor, turno, acuse_s=segundos, estado="acknowledged")
    atencion = pedir(cliente)["rows"][0]["attention"]
    assert atencion["cases"] == 3
    assert atencion["acknowledged"] == 3
    assert (atencion["p50_s"], atencion["p90_s"]) == (60, 600)


def test_un_caso_que_nadie_atendio_no_cuenta_como_un_cero(
    cliente: TestClient, motor: Engine
) -> None:
    """Se cuenta en `unattended`, que es donde duele, y no baja el percentil."""
    turno = turno_con(motor)
    caso_en(motor, turno, acuse_s=120, estado="acknowledged")
    caso_en(motor, turno, estado="auto_closed", codigo="expired")
    atencion = pedir(cliente)["rows"][0]["attention"]
    assert atencion == {
        "cases": 2,
        "acknowledged": 1,
        "unattended": 1,
        "p50_s": 120,
        "p90_s": 120,
    }


def test_sin_acuses_no_hay_percentiles(cliente: TestClient, motor: Engine) -> None:
    turno = turno_con(motor)
    caso_en(motor, turno)
    atencion = pedir(cliente)["rows"][0]["attention"]
    assert (atencion["cases"], atencion["p50_s"], atencion["p90_s"]) == (1, None, None)


# ========================================================================= la tasa de confirmación


def test_la_tasa_solo_mira_los_veredictos(cliente: TestClient, motor: Engine) -> None:
    """Tres confirmados y una falsa alarma son 75%. El barrido, el duplicado, el equipo roto y
    el que no contestó no opinan sobre el detector, y por eso se cuentan aparte."""
    turno = turno_con(motor)
    for codigo in ("confirmed_true", "confirmed_true", "confirmed_true", "false_alarm"):
        caso_en(motor, turno, estado="resolved", codigo=codigo)
    for codigo in ("expired", "duplicate", "device_fault", "driver_unreachable"):
        caso_en(motor, turno, estado="closed", codigo=codigo)
    caso_en(motor, turno)

    confirmacion = pedir(cliente)["rows"][0]["confirmation"]
    assert confirmacion == {
        "confirmed_true": 3,
        "false_alarm": 1,
        "rate": 0.75,
        "driver_unreachable": 1,
        "device_fault": 1,
        "duplicate": 1,
        "expired": 1,
        "pending": 1,
    }


def test_sin_veredictos_la_tasa_es_nula(cliente: TestClient, motor: Engine) -> None:
    turno = turno_con(motor)
    caso_en(motor, turno, estado="closed", codigo="expired")
    assert pedir(cliente)["rows"][0]["confirmation"]["rate"] is None


def test_los_casos_de_un_turno_de_otra_ventana_no_entran(
    cliente: TestClient, motor: Engine
) -> None:
    """El caso cuelga del turno, no de su propia fecha: es lo que mantiene a los tres
    indicadores hablando del mismo conjunto."""
    viejo = turno_con(motor, empieza=datetime(2026, 11, 20, tzinfo=UTC))
    caso_en(motor, viejo, abierto=ANCLA, acuse_s=30, estado="acknowledged")
    assert pedir(cliente)["rows"] == []


# ================================================================================== los permisos


def test_los_indicadores_funcionan_con_los_grants_de_la_consola(motor: Engine, dsn: str) -> None:
    """La consulta toca `shifts`, `trips`, `events`, `cases`, `drivers`, `devices` y
    `vehicles`. Las demás pruebas usan el motor de administración, que puede todo."""
    turno_con(motor, somnolencia=2)
    with motor.begin() as administrador:
        token = filas.sesion(administrador)
        administrador.execute(
            text(f"create role u_{CONSOLA} login password '{CLAVE_DE_ROL}' in role {CONSOLA}")
        )
    url = make_url(para_sqlalchemy(dsn)).set(username=f"u_{CONSOLA}", password=CLAVE_DE_ROL)
    de_la_consola = create_engine(url)
    try:
        app = crear(config=para_pruebas("ops-api"), motor=de_la_consola)
        with TestClient(app, headers={"Authorization": f"Bearer {token}"}) as consola:
            for agrupar in ("flota", "conductor", "equipo"):
                respuesta = consola.get("/v1/indicadores", params=VENTANA | {"agrupar": agrupar})
                assert respuesta.status_code == 200, respuesta.text
                assert respuesta.json()["rows"][0]["detection"]["incidents"] == 2
    finally:
        de_la_consola.dispose()
        with motor.begin() as administrador:
            administrador.execute(text(f"drop role if exists u_{CONSOLA}"))
