"""La puerta de la consola: contraseñas, bloqueos y sesiones, contra Postgres de verdad.

Lo que estas pruebas tienen que garantizar no es que el login funcione —eso se ve a la
primera—, sino las cuatro cosas que sólo se notan cuando alguien está probando:

1. **Que los rechazos no cuenten nada.** Un operador que no existe y una contraseña
   equivocada dan el mismo error y el mismo texto; si no, probar nombres es gratis.
2. **Que el bloqueo bloquee de verdad**, incluso con la contraseña correcta, y que no se
   extienda solo mientras está puesto: contar los intentos de alguien ya bloqueado deja que
   quien provocó el bloqueo lo mantenga para siempre sin acertar una sola vez.
3. **Que la sesión se pueda cerrar y se venza**, y que las dos cosas se distingan de un
   token inventado, porque la consola tiene que saber si mandar a alguien a entrar de nuevo
   o decirle que ya no trabaja acá.
4. **Que no haya ningún endpoint de casos sin la dependencia.** No por endpoint, sino
   recorriendo la aplicación: es la única forma de que el de mañana también la tenga.

Y una más, que es del esquema y no del servicio: que un caso no se pueda asignar a alguien
que no está en la base.
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from httpx import Response
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import IntegrityError, ProgrammingError

from swq_platform.db.dsn import para_sqlalchemy
from swq_platform.db.permisos import CONSOLA
from swq_platform.ops_api import crear
from swq_platform.ops_api.identidad import (
    DURACION_DEL_BLOQUEO,
    INTENTOS_ANTES_DEL_BLOQUEO,
    CredencialInvalida,
    abrir_sesion,
    autenticar,
    dar_de_alta,
)
from swq_platform.shared.configuracion import para_pruebas
from swq_platform.shared.secretos import huella

from . import filas

CLAVE = "clave-de-prueba-larga"
QUIEN = "despachadora"
CLAVE_DE_ROL = "prueba"


@pytest.fixture
def cliente(motor: Engine) -> Iterator[TestClient]:
    app = crear(config=para_pruebas("ops-api"), motor=motor)
    with TestClient(app) as abierto:
        yield abierto


def alta(motor: Engine, operator_id: str = QUIEN, clave: str = CLAVE) -> str:
    with motor.begin() as conexion:
        return dar_de_alta(conexion, operator_id, "Una Despachadora", secreto=clave)


def entrar(cliente: TestClient, operator_id: str = QUIEN, clave: str = CLAVE) -> Response:
    respuesta: Response = cliente.post(
        "/v1/sesion", json={"operator_id": operator_id, "password": clave}
    )
    return respuesta


# ============================================================================== el alta


def test_el_alta_devuelve_la_clave_y_guarda_solo_el_hash(motor: Engine) -> None:
    """Es el único momento en que la contraseña existe en claro del lado del servidor."""
    devuelta = alta(motor)
    assert devuelta == CLAVE
    with motor.begin() as conexion:
        guardado = conexion.execute(
            text("select secret_hash from operator_credentials where operator_id = :o"),
            {"o": QUIEN},
        ).scalar_one()
    assert guardado.startswith("scrypt$")
    assert CLAVE not in guardado


def test_el_alta_sin_clave_acuna_una(motor: Engine) -> None:
    """Que es lo que hay que hacer cuando la corre un administrador: nadie elige la
    contraseña de otro."""
    with motor.begin() as conexion:
        acunada = dar_de_alta(conexion, QUIEN, "Una Despachadora")
    assert len(acunada) >= 32


def test_una_clave_corta_no_se_guarda(motor: Engine) -> None:
    with motor.begin() as conexion, pytest.raises(ValueError, match="al menos"):
        dar_de_alta(conexion, QUIEN, "Una Despachadora", secreto="corta")


def test_rotar_la_clave_conserva_al_operador_y_levanta_el_bloqueo(motor: Engine) -> None:
    """Rotar la contraseña es lo que hace un administrador cuando alguien quedó afuera: si
    no levantara el bloqueo, la contraseña nueva tampoco serviría."""
    alta(motor)
    with motor.begin() as conexion:
        conexion.execute(
            text(
                "update operator_credentials set failed_attempts = 9, "
                "locked_until = now() + interval '10 minutes' where operator_id = :o"
            ),
            {"o": QUIEN},
        )
    alta(motor, clave="otra-clave-mas-larga")
    with motor.begin() as conexion:
        fila = conexion.execute(
            text(
                "select failed_attempts, locked_until, rotated_at "
                "from operator_credentials where operator_id = :o"
            ),
            {"o": QUIEN},
        ).one()
    assert (fila.failed_attempts, fila.locked_until) == (0, None)
    assert fila.rotated_at is not None


# ========================================================================== entrar y salir


def test_con_la_clave_correcta_se_abre_una_sesion(cliente: TestClient, motor: Engine) -> None:
    alta(motor)
    respuesta = entrar(cliente)
    assert respuesta.status_code == 200
    cuerpo = respuesta.json()
    assert cuerpo["operator_id"] == QUIEN
    assert cuerpo["name"] == "Una Despachadora"
    assert cuerpo["token_type"] == "Bearer"
    with motor.begin() as conexion:
        existe = conexion.execute(
            text("select operator_id from operator_sessions where token_hash = :h"),
            {"h": huella(cuerpo["token"])},
        ).scalar_one()
    assert existe == QUIEN


def test_la_sesion_abre_la_cola(cliente: TestClient, motor: Engine) -> None:
    """La prueba de que la puerta sirve para algo."""
    alta(motor)
    token = entrar(cliente).json()["token"]
    respuesta = cliente.get("/v1/casos", headers={"Authorization": f"Bearer {token}"})
    assert respuesta.status_code == 200


def test_la_clave_equivocada_y_el_operador_que_no_existe_dan_lo_mismo(
    cliente: TestClient, motor: Engine
) -> None:
    """Palabra por palabra lo mismo. Distinguirlos le diría a quien prueba cuáles de sus
    intentos vale la pena repetir, y de paso le entregaría la nómina."""
    alta(motor)
    mala = entrar(cliente, clave="esta-no-es-la-clave")
    fantasma = entrar(cliente, operator_id="no-trabaja-aca", clave=CLAVE)

    assert mala.status_code == fantasma.status_code == 401
    assert _sin_el_id(mala) == _sin_el_id(fantasma)
    assert mala.json()["type"] == "urn:swq:error:credencial-invalida"


def _sin_el_id(respuesta: Response) -> dict[str, object]:
    """El cuerpo menos `request_id`, que es distinto en cada petición por definición."""
    cuerpo: dict[str, object] = respuesta.json()
    return {clave: valor for clave, valor in cuerpo.items() if clave != "request_id"}


def test_un_operador_que_no_existe_no_deja_credencial(cliente: TestClient, motor: Engine) -> None:
    """Contar el fallo de alguien que no existe exigiría crearle una fila, y entonces
    cualquiera llenaría la tabla de credenciales con nombres inventados."""
    entrar(cliente, operator_id="no-trabaja-aca")
    with motor.begin() as conexion:
        cuantas = conexion.execute(
            text("select count(*) from operator_credentials where operator_id = :o"),
            {"o": "no-trabaja-aca"},
        ).scalar_one()
    assert cuantas == 0


def test_el_operador_revocado_recibe_403_y_no_401(cliente: TestClient, motor: Engine) -> None:
    """401 invita a reintentar con otra credencial, y acá no hay ninguna que funcione."""
    alta(motor)
    with motor.begin() as conexion:
        conexion.execute(
            text("update operators set revoked_at = now() where operator_id = :o"), {"o": QUIEN}
        )
    respuesta = entrar(cliente)
    assert respuesta.status_code == 403
    assert respuesta.json()["type"] == "urn:swq:error:operador-revocado"


def test_cerrar_sesion_la_deja_sin_servir(cliente: TestClient, motor: Engine) -> None:
    alta(motor)
    token = entrar(cliente).json()["token"]
    cabecera = {"Authorization": f"Bearer {token}"}

    assert cliente.delete("/v1/sesion", headers=cabecera).status_code == 204
    assert cliente.get("/v1/casos", headers=cabecera).status_code == 401


def test_cerrar_dos_veces_no_es_un_error(cliente: TestClient, motor: Engine) -> None:
    """Cerrar una sesión cerrada tiene el mismo resultado que cerrarla la primera vez. Un
    error ahí le daría a quien prueba tokens una forma de saber cuáles existen."""
    alta(motor)
    token = entrar(cliente).json()["token"]
    cabecera = {"Authorization": f"Bearer {token}"}
    assert cliente.delete("/v1/sesion", headers=cabecera).status_code == 204
    assert cliente.delete("/v1/sesion", headers=cabecera).status_code == 204


def test_cerrar_una_sesion_no_cierra_las_demas(cliente: TestClient, motor: Engine) -> None:
    """La misma persona en dos computadores. Salir de uno no la saca del otro."""
    alta(motor)
    uno = entrar(cliente).json()["token"]
    otro = entrar(cliente).json()["token"]

    cliente.delete("/v1/sesion", headers={"Authorization": f"Bearer {uno}"})
    assert cliente.get("/v1/casos", headers={"Authorization": f"Bearer {otro}"}).status_code == 200


# ============================================================================== el bloqueo


def test_diez_fallos_bloquean_la_credencial(cliente: TestClient, motor: Engine) -> None:
    """Y el que bloquea es el décimo, no el undécimo: el tope es la cantidad de intentos
    que se toleran, no la cantidad después de la cual recién se mira."""
    alta(motor)
    for _ in range(INTENTOS_ANTES_DEL_BLOQUEO):
        assert entrar(cliente, clave="esta-no-es-la-clave").status_code == 401

    with motor.begin() as conexion:
        fila = conexion.execute(
            text(
                "select failed_attempts, locked_until > now() as bloqueado "
                "from operator_credentials where operator_id = :o"
            ),
            {"o": QUIEN},
        ).one()
    assert fila.failed_attempts == INTENTOS_ANTES_DEL_BLOQUEO
    assert fila.bloqueado


def test_bloqueada_no_sirve_ni_con_la_clave_correcta(cliente: TestClient, motor: Engine) -> None:
    """Es el punto entero del bloqueo. Si la contraseña correcta entrara igual, el bloqueo
    sería un adorno: quien está probando llega a la correcta por definición."""
    alta(motor)
    _bloquear(motor)
    respuesta = entrar(cliente)
    assert respuesta.status_code == 429
    assert respuesta.json()["type"] == "urn:swq:error:operador-bloqueado"


def test_el_bloqueo_no_se_extiende_mientras_esta_puesto(cliente: TestClient, motor: Engine) -> None:
    """Contar los intentos de alguien ya bloqueado dejaría que quien provocó el bloqueo lo
    mantenga para siempre sin acertar una sola contraseña."""
    alta(motor)
    _bloquear(motor)
    antes = _credencial(motor)
    entrar(cliente, clave="esta-no-es-la-clave")

    assert _credencial(motor) == antes


def test_el_bloqueo_se_libera_solo(cliente: TestClient, motor: Engine) -> None:
    """A las tres de la mañana no hay administrador. Se simula adelantando el reloj del
    bloqueo, que es la única parte de esto que no se puede esperar quince minutos."""
    alta(motor)
    _bloquear(motor, hace=DURACION_DEL_BLOQUEO + timedelta(minutes=1))
    assert entrar(cliente).status_code == 200


def test_entrar_bien_reinicia_el_contador(cliente: TestClient, motor: Engine) -> None:
    """Nueve errores de tipeo y un acierto no dejan a nadie a un error del bloqueo."""
    alta(motor)
    for _ in range(INTENTOS_ANTES_DEL_BLOQUEO - 1):
        entrar(cliente, clave="esta-no-es-la-clave")
    assert entrar(cliente).status_code == 200
    assert _credencial(motor)[0] == 0


def _bloquear(motor: Engine, hace: timedelta = timedelta(0)) -> None:
    """Deja la credencial bloqueada. `hace` corre el fin del bloqueo hacia atrás."""
    with motor.begin() as conexion:
        conexion.execute(
            text(
                "update operator_credentials set failed_attempts = :tope, "
                "locked_until = now() + :castigo - :hace where operator_id = :o"
            ),
            {
                "o": QUIEN,
                "tope": INTENTOS_ANTES_DEL_BLOQUEO,
                "castigo": DURACION_DEL_BLOQUEO,
                "hace": hace,
            },
        )


def _credencial(motor: Engine) -> tuple[int, datetime | None]:
    with motor.begin() as conexion:
        fila = conexion.execute(
            text(
                "select failed_attempts, locked_until from operator_credentials "
                "where operator_id = :o"
            ),
            {"o": QUIEN},
        ).one()
    return fila.failed_attempts, fila.locked_until


# ============================================================================== la sesión


def test_sin_cabecera_es_sin_sesion(cliente: TestClient) -> None:
    respuesta = cliente.get("/v1/casos")
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:sin-sesion"


def test_un_token_inventado_es_credencial_invalida(cliente: TestClient) -> None:
    respuesta = cliente.get("/v1/casos", headers={"Authorization": "Bearer inventado"})
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:credencial-invalida"


def test_una_sesion_vencida_se_distingue_de_una_que_no_existe(
    cliente: TestClient, motor: Engine
) -> None:
    """Son dos pantallas distintas: «vuelve a entrar» y «esa sesión nunca existió»."""
    alta(motor)
    token = entrar(cliente).json()["token"]
    with motor.begin() as conexion:
        conexion.execute(
            text("update operator_sessions set expires_at = now() - interval '1 minute'"),
        )
    respuesta = cliente.get("/v1/casos", headers={"Authorization": f"Bearer {token}"})
    assert respuesta.status_code == 401
    assert respuesta.json()["type"] == "urn:swq:error:sesion-vencida"


def test_revocar_al_operador_corta_la_sesion_que_ya_tenia(
    cliente: TestClient, motor: Engine
) -> None:
    """Y con 403: a alguien a quien echaron no se le dice «vuelve a entrar»."""
    alta(motor)
    token = entrar(cliente).json()["token"]
    with motor.begin() as conexion:
        conexion.execute(
            text("update operators set revoked_at = now() where operator_id = :o"), {"o": QUIEN}
        )
    respuesta = cliente.get("/v1/casos", headers={"Authorization": f"Bearer {token}"})
    assert respuesta.status_code == 403
    assert respuesta.json()["type"] == "urn:swq:error:operador-revocado"


def test_el_orden_es_revocacion_antes_que_vencimiento(cliente: TestClient, motor: Engine) -> None:
    """Un revocado con la sesión vencida tiene que recibir «deja de hablar» y no «vuelve a
    entrar», porque lo segundo lo manda a probar la contraseña para siempre."""
    alta(motor)
    token = entrar(cliente).json()["token"]
    with motor.begin() as conexion:
        conexion.execute(text("update operator_sessions set expires_at = now() - interval '1 day'"))
        conexion.execute(
            text("update operators set revoked_at = now() where operator_id = :o"), {"o": QUIEN}
        )
    assert cliente.get("/v1/casos", headers={"Authorization": f"Bearer {token}"}).status_code == 403


# ===================================================================== ninguna puerta falsa


def test_todas_las_rutas_de_casos_exigen_la_sesion(motor: Engine) -> None:
    """Recorre la aplicación en vez de probar endpoint por endpoint.

    Es la diferencia entre una regla y una costumbre: el día que alguien agregue el endpoint
    de «tomar el caso» y lo cuelgue en otra parte, esto falla sin que nadie se tenga que
    acordar de agregarle una prueba. Las dos excepciones están escritas acá y no en un
    comentario: la puerta misma y la salud del proceso.
    """
    app = crear(config=para_pruebas("ops-api"), motor=motor)
    abiertas = {"/v1/sesion", "/salud", "/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"}
    sin_sesion = [
        f"{sorted(ruta.methods or [])} {ruta.path}"
        for ruta in app.routes
        if isinstance(ruta, APIRoute)
        and ruta.path not in abiertas
        and not any(uno.call is autenticar for uno in ruta.dependant.dependencies)
    ]
    assert sin_sesion == []


# ======================================================================== el esquema y el rol


def test_un_caso_no_se_puede_asignar_a_alguien_que_no_existe(motor: Engine) -> None:
    """La mitad del criterio de salida de la fase 3, y es una llave foránea, no un `if`."""
    with motor.begin() as conexion:
        identificador = filas.caso(conexion)
    with pytest.raises(IntegrityError), motor.begin() as conexion:
        conexion.execute(
            text("update cases set state = 'assigned', assigned_to = :a where id = :i"),
            {"i": identificador, "a": "no-trabaja-aca"},
        )


def test_la_auditoria_no_acepta_un_actor_que_no_existe(motor: Engine) -> None:
    """Una auditoría que dice que algo lo hizo alguien que no está en la base no contesta
    la pregunta para la que existe."""
    with motor.begin() as conexion:
        identificador = filas.caso(conexion)
    with pytest.raises(IntegrityError), motor.begin() as conexion:
        conexion.execute(
            text(
                "insert into case_activities (case_id, actor, action) "
                "values (:c, 'no-trabaja-aca', 'assigned')"
            ),
            {"c": identificador},
        )


def test_entrar_funciona_con_los_grants_de_la_consola(motor: Engine, dsn: str) -> None:
    """Abrir sesión escribe tres cosas —el contador, el bloqueo y la fila de la sesión— y
    las tres están concedidas por columna. Con el motor de administración todo pasa igual y
    el error saldría en producción."""
    alta(motor)
    with motor.begin() as administrador:
        administrador.execute(
            text(f"create role u_{CONSOLA} login password '{CLAVE_DE_ROL}' in role {CONSOLA}")
        )
    url = make_url(para_sqlalchemy(dsn)).set(username=f"u_{CONSOLA}", password=CLAVE_DE_ROL)
    de_la_consola = create_engine(url)
    try:
        with de_la_consola.begin() as conexion, pytest.raises(CredencialInvalida):
            abrir_sesion(conexion, QUIEN, "esta-no-es-la-clave")
        with de_la_consola.begin() as conexion:
            abierta = abrir_sesion(conexion, QUIEN, CLAVE)
        assert abierta.operator_id == QUIEN
    finally:
        de_la_consola.dispose()
        with motor.begin() as administrador:
            administrador.execute(text(f"drop role if exists u_{CONSOLA}"))


def test_la_consola_no_puede_dar_de_alta_a_nadie(motor: Engine, dsn: str) -> None:
    """Dar de alta es un procedimiento con un administrador, igual que enrolar un equipo:
    el servicio expuesto no tiene `insert` sobre `operators`."""
    with motor.begin() as administrador:
        administrador.execute(
            text(f"create role u_{CONSOLA} login password '{CLAVE_DE_ROL}' in role {CONSOLA}")
        )
    url = make_url(para_sqlalchemy(dsn)).set(username=f"u_{CONSOLA}", password=CLAVE_DE_ROL)
    de_la_consola = create_engine(url)
    try:
        with pytest.raises(ProgrammingError), de_la_consola.begin() as conexion:
            dar_de_alta(conexion, "colado", "Un Colado", secreto=CLAVE)
    finally:
        de_la_consola.dispose()
        with motor.begin() as administrador:
            administrador.execute(text(f"drop role if exists u_{CONSOLA}"))


def test_el_bloqueo_tiene_un_tope_con_sentido() -> None:
    """Una guarda contra el cambio distraído: con el tope en uno, cualquier error de tipeo
    deja a alguien afuera; sin bloqueo, scrypt es lo único entre una contraseña y un
    diccionario."""
    assert 3 <= INTENTOS_ANTES_DEL_BLOQUEO <= 20
    assert timedelta(minutes=1) <= DURACION_DEL_BLOQUEO <= timedelta(hours=1)


def test_un_caso_asignado_a_alguien_que_existe_si_entra(motor: Engine) -> None:
    """La contracara, para que la prueba de arriba no pase por una razón equivocada."""
    with motor.begin() as conexion:
        identificador = filas.caso(conexion)
        quien = filas.operador(conexion)
        conexion.execute(
            text("update cases set state = 'assigned', assigned_to = :a where id = :i"),
            {"i": identificador, "a": quien},
        )
        asignado = conexion.execute(
            text("select assigned_to from cases where id = :i"), {"i": identificador}
        ).scalar_one()
    assert asignado == quien


def test_la_sesion_de_un_operador_borrado_no_puede_quedar_huerfana(motor: Engine) -> None:
    """Por eso un operador se revoca en vez de borrarse: la base no deja borrarlo mientras
    tenga sesiones, ni casos, ni filas de auditoría."""
    with motor.begin() as conexion:
        filas.sesion(conexion)
    with pytest.raises(IntegrityError), motor.begin() as conexion:
        conexion.execute(
            text("delete from operators where operator_id = :o"), {"o": filas.OPERADORA}
        )


def test_un_uuid_cualquiera_no_abre_ninguna_puerta(cliente: TestClient) -> None:
    """El caso que no existe, pero sin sesión: primero la puerta y después el 404."""
    respuesta = cliente.get(f"/v1/casos/{uuid4()}")
    assert respuesta.status_code == 401
