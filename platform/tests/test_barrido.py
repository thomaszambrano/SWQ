"""El barrido del reloj, probado contra Postgres de verdad (ADR 031).

Acá no hay outbox. Las pruebas escriben un caso vencido —lo que el worker habría dejado
horas antes— y corren `barrer`, que es lo que corre en producción cada minuto. Lo que se
afirma no es que la consulta encuentre el caso, sino lo contrario: que **no** cierre nada
que alguien haya tocado, porque el error caro de esta pieza es cerrarle en las narices un
caso al despachador que lo acaba de tomar.

El corte entra por parámetro (`ahora=`) en vez de moverse el reloj: un tope de abandono de
doce horas no se cruza esperando.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.exc import DataError

from swq_platform.worker import ReglaDelBarrido, ReglaDelWorker, barrer
from swq_platform.worker.lazo import correr

from . import filas

AHORA = datetime(2026, 12, 25, 18, 0, tzinfo=UTC)
"""La hora desde la que se barre. Fija y no `now()`: «vencido hace trece horas» sólo se
puede escribir si la hora del barrido es conocida."""

VENCIDO = timedelta(hours=13)
"""Vencido hace más que el tope de abandono de doce horas, o sea, abandonado."""


def regla(**cambios: Any) -> ReglaDelWorker:
    return ReglaDelWorker(barrido=ReglaDelBarrido(**cambios))


def _caso(
    motor: Engine,
    *,
    vencido_hace: timedelta | None = VENCIDO,
    estado: str = "open",
    asignado: str | None = None,
    reconocido: bool = False,
) -> UUID:
    """Un caso crítico como el que el worker deja al agrupar, con el plazo ya cumplido."""
    identificador = uuid4()
    plazo = None if vencido_hace is None else AHORA - vencido_hace
    # Las dos mitades de un cierre van juntas o la restricción `un_caso_cerrado_tiene_cuando`
    # no acepta la fila: `assigned` y `acknowledged` no son cierres y no llevan fecha.
    cerrado = estado in ("resolved", "closed", "auto_closed")
    with motor.begin() as conexion:
        if asignado is not None:
            filas.operador(conexion, asignado)
        conexion.execute(
            text(
                "insert into cases "
                "(id, opened_at, state, severity, assigned_to, acknowledged_at, sla_due_at, "
                " resolved_at, resolution_code, created_at) "
                "values (:i, :abierto, :estado, 'critical', :asignado, :reconocido, :plazo, "
                " :resuelto, :codigo, now())"
            ),
            {
                "i": identificador,
                "abierto": AHORA - timedelta(days=1),
                "estado": estado,
                "asignado": asignado,
                "reconocido": AHORA - timedelta(hours=12) if reconocido else None,
                "plazo": plazo,
                "resuelto": AHORA - timedelta(hours=1) if cerrado else None,
                "codigo": "confirmed_true" if cerrado else None,
            },
        )
    return identificador


def _caso_en_la_base(motor: Engine, identificador: UUID) -> Any:
    with motor.connect() as conexion:
        return conexion.execute(
            text(
                "select state, resolution_code, resolved_at, assigned_to from cases where id = :i"
            ),
            {"i": identificador},
        ).one()


def _actividad(motor: Engine, identificador: UUID) -> list[Any]:
    with motor.connect() as conexion:
        return list(
            conexion.execute(
                text(
                    "select action, actor, from_state, to_state, note from case_activities "
                    "where case_id = :i order by id"
                ),
                {"i": identificador},
            )
        )


# --------------------------------------------------------------- lo que se cierra


def test_un_caso_abandonado_se_cierra_solo(motor: Engine) -> None:
    """Un caso que pasó un cambio de turno entero sin que nadie lo mirara. Dejarlo en la
    cola es cómo el despachador deja de leerla."""
    identificador = _caso(motor)

    barrida = barrer(motor, regla(), ahora=AHORA)

    assert barrida.revisados == 1
    assert barrida.cerrados == 1
    assert not barrida.vacia

    caso = _caso_en_la_base(motor, identificador)
    assert caso.state == "auto_closed", "no es `closed`: nadie lo cerró"
    assert caso.resolution_code == "expired"
    assert caso.resolved_at is not None


def test_el_cierre_queda_en_la_auditoria_y_sin_actor(motor: Engine) -> None:
    """Que no haya actor **es** el dato: escribir ahí el nombre del servicio sería decir que
    un proceso atendió el caso."""
    identificador = _caso(motor)

    barrer(motor, regla(), ahora=AHORA)

    actividades = _actividad(motor, identificador)
    assert len(actividades) == 1
    actividad = actividades[0]
    assert actividad.action == "auto_closed"
    assert actividad.actor is None
    assert actividad.from_state == "open"
    assert actividad.to_state == "auto_closed"
    assert actividad.note is not None


def test_un_barrido_sin_nada_que_cerrar_no_toca_nada(motor: Engine) -> None:
    barrida = barrer(motor, regla(), ahora=AHORA)

    assert barrida.vacia
    assert barrida.cerrados == 0


# ------------------------------------------------------------- lo que no se cierra


def test_un_caso_tarde_no_esta_abandonado(motor: Engine) -> None:
    """Vencido hace diez minutos no es abandonado, es tarde, y eso la cola ya lo muestra.
    Cerrarlo sería borrar de la cola el caso que el despachador está por tomar."""
    identificador = _caso(motor, vencido_hace=timedelta(minutes=10))

    barrida = barrer(motor, regla(), ahora=AHORA)

    assert barrida.vacia
    assert _caso_en_la_base(motor, identificador).state == "open"


def test_un_caso_que_alguien_tomo_no_se_cierra(motor: Engine) -> None:
    """Alguien lo tiene asignado y lleva horas llamando. El plazo venció, pero el caso sí
    se está atendiendo, que es lo que el plazo mide."""
    identificador = _caso(motor, asignado="despachador@flota")

    barrida = barrer(motor, regla(), ahora=AHORA)

    assert barrida.vacia
    assert _caso_en_la_base(motor, identificador).state == "open"


def test_un_caso_con_acuse_no_se_cierra(motor: Engine) -> None:
    """El acuse es la prueba de que alguien lo vio. Un caso visto y no resuelto es trabajo
    pendiente, no trabajo abandonado."""
    identificador = _caso(motor, reconocido=True)

    barrida = barrer(motor, regla(), ahora=AHORA)

    assert barrida.vacia
    assert _caso_en_la_base(motor, identificador).state == "open"


def test_un_caso_sin_plazo_no_vence(motor: Engine) -> None:
    """El plazo lo pone el worker al abrir (ADR 030), así que un caso sin él es uno que
    alguien editó a mano. Adivinar cuándo debía atenderse sería inventarlo."""
    identificador = _caso(motor, vencido_hace=None)

    barrida = barrer(motor, regla(), ahora=AHORA)

    assert barrida.vacia
    assert _caso_en_la_base(motor, identificador).state == "open"


@pytest.mark.parametrize("estado", ["assigned", "acknowledged", "resolved", "closed"])
def test_un_caso_que_no_esta_abierto_no_se_barre(motor: Engine, estado: str) -> None:
    identificador = _caso(motor, estado=estado, asignado="despachador@flota")

    barrida = barrer(motor, regla(), ahora=AHORA)

    assert barrida.vacia
    assert _caso_en_la_base(motor, identificador).state == estado


# ------------------------------------------------------------------ la carrera


def test_barrer_dos_veces_cierra_una_sola(motor: Engine) -> None:
    """La misma propiedad que hace que dos réplicas del worker no cierren dos veces: las
    condiciones viven adentro del `update`, y al segundo no le coincide ninguna fila."""
    identificador = _caso(motor)

    primera = barrer(motor, regla(), ahora=AHORA)
    segunda = barrer(motor, regla(), ahora=AHORA)

    assert primera.cerrados == 1
    assert segunda.vacia
    assert len(_actividad(motor, identificador)) == 1


def test_la_funcion_no_cierra_un_caso_que_dejo_de_estar_abandonado(motor: Engine) -> None:
    """Lo que pasa cuando alguien toma el caso entre el `select` de candidatos y el cierre.
    La función devuelve `false`, y `false` no es un error: es el resultado correcto."""
    identificador = _caso(motor)
    with motor.begin() as conexion:
        quien = filas.operador(conexion, "despachador")
        conexion.execute(
            text("update cases set assigned_to = :a where id = :i"),
            {"i": identificador, "a": quien},
        )

    with motor.begin() as conexion:
        cerrado = conexion.execute(
            text("select swq_cerrar_caso_por_vencimiento(:i, :corte)"),
            {"i": identificador, "corte": AHORA - timedelta(hours=12)},
        ).scalar_one()

    assert cerrado is False
    assert _actividad(motor, identificador) == []


def test_la_funcion_con_un_uuid_cualquiera_no_hace_nada(motor: Engine) -> None:
    """Lo peor que puede hacer quien la llame con un uuid inventado es nada. Es la razón por
    la que las condiciones van adentro y no en la consulta que la llama."""
    with motor.begin() as conexion:
        cerrado = conexion.execute(
            text("select swq_cerrar_caso_por_vencimiento(:i, :corte)"),
            {"i": uuid4(), "corte": AHORA},
        ).scalar_one()

    assert cerrado is False


def test_la_funcion_fija_su_search_path(motor: Engine) -> None:
    """Sin `set search_path`, quien la llame puede poner adelante un esquema suyo con una
    tabla `cases` falsa y la función la escribiría con los privilegios del dueño. Es el
    error clásico del `security definer`, y es una omisión que no se nota probando lo que la
    función hace: hay que preguntarle a `pg_proc`."""
    with motor.connect() as conexion:
        fila = conexion.execute(
            text(
                "select prosecdef, proconfig from pg_proc "
                "where proname = 'swq_cerrar_caso_por_vencimiento'"
            )
        ).one()

    assert fila.prosecdef is True, "sin `security definer` no hay privilegio que prestar"
    fijado = [ajuste for ajuste in (fila.proconfig or []) if ajuste.startswith("search_path=")]
    assert len(fijado) == 1
    assert "pg_catalog" in fijado[0]


# --------------------------------------------------------------------- el tope


def test_el_barrido_respeta_su_tope(motor: Engine) -> None:
    """Lo mismo que `filas_por_pasada` en el lazo: que el barrido termine. Un worker que
    arranca después de una semana caído no se puede quedar en el primero."""
    _caso(motor)
    _caso(motor)

    primera = barrer(motor, regla(casos_por_barrido=1), ahora=AHORA)

    assert primera.revisados == 1
    assert primera.cerrados == 1
    assert _abiertos(motor) == 1

    segunda = barrer(motor, regla(casos_por_barrido=1), ahora=AHORA)

    assert segunda.cerrados == 1
    assert _abiertos(motor) == 0


def _abiertos(motor: Engine) -> int:
    with motor.connect() as conexion:
        return int(
            conexion.execute(text("select count(*) from cases where state = 'open'")).scalar_one()
        )


# ----------------------------------------------------------- el barrido en el lazo


def _tres_vueltas() -> Callable[[], bool]:
    """Un `parar` que deja correr tres vueltas del lazo y después lo detiene."""
    vueltas = 0

    def parar() -> bool:
        nonlocal vueltas
        vueltas += 1
        return vueltas > 3

    return parar


def test_el_lazo_barre_al_arrancar_sin_que_nadie_encole_nada(motor: Engine) -> None:
    """Lo que distingue al barrido de todo lo demás que hace el worker: no hay fila que lo
    pida. El outbox está vacío, el lazo arranca y el caso abandonado queda cerrado.

    Con el reloj clavado en cero, el barrido corre una sola vez en las tres vueltas: pasado
    el primero, el intervalo no se cumple. Dos casos y un tope de uno es cómo se ve eso —si
    barriera en cada vuelta, el segundo también estaría cerrado—.
    """
    # El más viejo primero: el barrido ordena por plazo, y con dos plazos iguales cuál de
    # los dos cierra quedaría al azar.
    identificador = _caso(motor, vencido_hace=timedelta(days=2))
    _caso(motor)

    correr(
        motor,
        regla(casos_por_barrido=1, intervalo_s=60.0),
        parar=_tres_vueltas(),
        dormir=lambda _: None,
        reloj=lambda: 0.0,
    )

    assert _abiertos(motor) == 1, "barrió una vez, no tres"
    assert len(_actividad(motor, identificador)) == 1


def test_el_lazo_vuelve_a_barrer_cuando_pasa_el_intervalo(motor: Engine) -> None:
    """Y con el reloj avanzando, el segundo caso se cierra en la vuelta siguiente. El reloj
    es `monotonic` y no la hora de pared: un ajuste de NTP hacia atrás dejaría el barrido
    dormido hasta que la hora alcanzara otra vez a la que ya pasó."""
    _caso(motor)
    _caso(motor)
    marcas = count(0.0, 100.0)

    correr(
        motor,
        regla(casos_por_barrido=1, intervalo_s=60.0),
        parar=_tres_vueltas(),
        dormir=lambda _: None,
        reloj=lambda: next(marcas),
    )

    assert _abiertos(motor) == 0


# ----------------------------------------------------------------------- la regla


def test_la_regla_del_barrido_sale_del_entorno() -> None:
    leida = ReglaDelWorker.desde_el_entorno(
        {
            "SWQ_TOPE_DE_ABANDONO_MIN": "90",
            "SWQ_CASOS_POR_BARRIDO": "7",
            "SWQ_INTERVALO_DEL_BARRIDO_S": "0.25",
        }
    )
    assert leida.barrido.tope_de_abandono == timedelta(minutes=90)
    assert leida.barrido.casos_por_barrido == 7
    assert leida.barrido.intervalo_s == 0.25


def test_el_tope_de_abandono_por_omision_es_un_turno_entero() -> None:
    """Doce horas y no una: el caso tiene que haber pasado un cambio de turno entero sin que
    nadie lo mirara."""
    assert ReglaDelWorker().barrido.tope_de_abandono == timedelta(hours=12)


def test_la_funcion_no_acepta_cualquier_cosa_como_caso(motor: Engine) -> None:
    """Parámetros tipados y sin SQL dinámico: no hay nada que concatenar y por lo tanto nada
    que inyectar. Postgres rechaza el texto antes de que el cuerpo corra."""
    with motor.begin() as conexion, pytest.raises(DataError):
        conexion.execute(text("select swq_cerrar_caso_por_vencimiento('no soy un uuid', now())"))
