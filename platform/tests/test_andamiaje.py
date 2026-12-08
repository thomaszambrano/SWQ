"""Lo que la fábrica de aplicaciones promete, comprobado una por una.

Estas pruebas no miran ningún endpoint de negocio —todavía no hay— sino las garantías que
todos los servicios heredan: el identificador de petición, la forma del error, el tope del
cuerpo, la diferencia entre los dos endpoints de salud y que la documentación no se
publique en producción.

Son las que impiden que la próxima aplicación que alguien arme «a mano, que es más rápido»
quede sin ninguna de las cinco.
"""

from __future__ import annotations

import json
from collections.abc import Iterator

import pytest
from fastapi import APIRouter, FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine

from swq_platform.shared import errores
from swq_platform.shared.app import crear_app
from swq_platform.shared.configuracion import Configuracion, Entorno, para_pruebas
from swq_platform.shared.peticion import CABECERA

CUERPO_CHICO = 2048


def _rutas() -> APIRouter:
    rutas = APIRouter(prefix="/prueba")

    @rutas.get("/bien")
    def bien() -> dict[str, bool]:
        return {"bien": True}

    @rutas.post("/eco")
    def eco(cuerpo: dict[str, object]) -> dict[str, int]:
        return {"claves": len(cuerpo)}

    @rutas.get("/revienta")
    def revienta() -> dict[str, str]:
        raise RuntimeError("el DSN era postgresql://usuario:clave@maquina/base")

    return rutas


def _app(motor: Engine, config: Configuracion | None = None) -> FastAPI:
    return crear_app(
        servicio="pruebas",
        titulo="pruebas",
        descripcion="pruebas",
        rutas=_rutas(),
        config=config or para_pruebas(maximo_de_bytes_por_peticion=CUERPO_CHICO),
        motor=motor,
    )


@pytest.fixture
def cliente(motor: Engine) -> Iterator[TestClient]:
    with TestClient(_app(motor)) as abierto:
        yield abierto


# ------------------------------------------------------------- el identificador de petición


def test_cada_respuesta_trae_su_identificador(cliente: TestClient) -> None:
    respuesta = cliente.get("/prueba/bien")
    assert respuesta.status_code == 200
    assert len(respuesta.headers[CABECERA]) == 32


def test_dos_peticiones_no_comparten_identificador(cliente: TestClient) -> None:
    """Si se repitiera, el registro dejaría de servir justo para lo que existe."""
    primera = cliente.get("/prueba/bien").headers[CABECERA]
    segunda = cliente.get("/prueba/bien").headers[CABECERA]
    assert primera != segunda


def test_el_identificador_del_cliente_no_se_adopta(cliente: TestClient) -> None:
    """Un equipo con el identificador fijo en una constante no puede aplastar el registro
    de todos los demás: el servidor acuña el suyo, pase lo que pase."""
    mio = "yo-lo-mando-siempre-igual"
    respuesta = cliente.get("/prueba/bien", headers={CABECERA: mio})
    assert respuesta.headers[CABECERA] != mio


def test_un_identificador_con_salto_de_linea_se_descarta(cliente: TestClient) -> None:
    """Es la mitad de una inyección en el registro; la otra mitad sería imprimirlo."""
    from swq_platform.shared.peticion import FORMA_ACEPTABLE

    assert FORMA_ACEPTABLE.match("equipo-7:lote-3") is not None
    assert FORMA_ACEPTABLE.match("algo\nnivel=CRITICAL mensaje=falso") is None
    assert FORMA_ACEPTABLE.match("x" * 65) is None


# ---------------------------------------------------------------------- la forma del error


def test_el_404_sale_en_problem_json(cliente: TestClient) -> None:
    respuesta = cliente.get("/no-existe-esta-ruta")
    assert respuesta.status_code == 404
    assert respuesta.headers["content-type"].startswith(errores.TIPO_DE_CONTENIDO)
    cuerpo = respuesta.json()
    assert cuerpo["type"] == f"{errores.PREFIJO_DE_TIPO}no-existe"
    assert cuerpo["status"] == 404
    assert cuerpo["request_id"] == respuesta.headers[CABECERA]


def test_el_error_de_validacion_dice_donde_pero_no_que(cliente: TestClient) -> None:
    """La entrada del cliente no vuelve en la respuesta: eso es eco, y lo que entró no lo
    mandó necesariamente quien va a leer la salida."""
    identificacion = "CC-1098765432"
    respuesta = cliente.post("/prueba/eco", content=json.dumps([identificacion]))

    assert respuesta.status_code == 422
    cuerpo = respuesta.json()
    assert cuerpo["type"] == f"{errores.PREFIJO_DE_TIPO}cuerpo-invalido"
    assert cuerpo["errores"][0]["loc"] == ["body"]
    assert identificacion not in respuesta.text


def test_una_excepcion_inesperada_no_cuenta_nada_en_produccion(motor: Engine) -> None:
    """El mensaje de la excepción trae un DSN con clave. En producción no sale."""
    config = para_pruebas(entorno=Entorno.PRODUCCION)
    with TestClient(_app(motor, config), raise_server_exceptions=False) as cliente:
        respuesta = cliente.get("/prueba/revienta")

    assert respuesta.status_code == 500
    assert "clave@maquina" not in respuesta.text
    assert respuesta.json()["request_id"] == respuesta.headers[CABECERA]


def test_fuera_de_produccion_el_detalle_si_sale(motor: Engine) -> None:
    """Es la mitad útil de la decisión: en desarrollo, esconder el error cuesta una hora."""
    with TestClient(_app(motor), raise_server_exceptions=False) as cliente:
        respuesta = cliente.get("/prueba/revienta")

    assert respuesta.status_code == 500
    assert "clave@maquina" in respuesta.json()["detail"]


# --------------------------------------------------------------------- el tope del cuerpo


def test_un_cuerpo_sobre_el_tope_se_rechaza_con_413(cliente: TestClient) -> None:
    enorme = json.dumps({"relleno": "x" * (CUERPO_CHICO * 2)})
    respuesta = cliente.post("/prueba/eco", content=enorme)

    assert respuesta.status_code == 413
    assert respuesta.json()["type"] == f"{errores.PREFIJO_DE_TIPO}cuerpo-demasiado-grande"


def test_el_tope_tambien_atrapa_al_que_no_declara_longitud(cliente: TestClient) -> None:
    """Sin `Content-Length` —`Transfer-Encoding: chunked`— el tope tiene que seguir
    siendo un tope, o deja de serlo para quien le importa saltárselo."""

    def por_pedazos() -> Iterator[bytes]:
        yield b'{"relleno": "'
        for _ in range(10):
            yield b"x" * CUERPO_CHICO
        yield b'"}'

    respuesta = cliente.post("/prueba/eco", content=por_pedazos())
    assert respuesta.status_code == 413


def test_un_cuerpo_bajo_el_tope_pasa(cliente: TestClient) -> None:
    respuesta = cliente.post("/prueba/eco", json={"a": 1, "b": 2})
    assert respuesta.status_code == 200
    assert respuesta.json() == {"claves": 2}


# -------------------------------------------------------------------------------- salud


def test_vivo_no_toca_la_base(motor: Engine) -> None:
    """La prueba es el punto entero de tener dos endpoints: con la base caída, `/salud`
    sigue diciendo que sí, y por eso el orquestador no reinicia la flota de réplicas
    cuando lo que se cayó fue Postgres."""
    roto = create_engine("postgresql+psycopg://nadie:nada@127.0.0.1:1/ninguna")
    with TestClient(_app(roto)) as cliente:
        assert cliente.get("/salud").status_code == 200

        listo = cliente.get("/listo")
        assert listo.status_code == 503
        assert listo.json()["type"] == f"{errores.PREFIJO_DE_TIPO}base-no-disponible"
    roto.dispose()


def test_listo_consulta_la_base(cliente: TestClient) -> None:
    respuesta = cliente.get("/listo")
    assert respuesta.status_code == 200
    assert respuesta.json()["estado"] == "listo"


# ----------------------------------------------------------------- la documentación publicada


def test_en_produccion_no_hay_documentacion_interactiva(motor: Engine) -> None:
    """`/docs` le enumera a cualquiera la forma exacta de todo lo que el servicio acepta,
    y éste está expuesto a los equipos en campo."""
    with TestClient(_app(motor, para_pruebas(entorno=Entorno.PRODUCCION))) as cliente:
        assert cliente.get("/docs").status_code == 404
        assert cliente.get("/openapi.json").status_code == 404


def test_fuera_de_produccion_si_la_hay(cliente: TestClient) -> None:
    assert cliente.get("/openapi.json").status_code == 200


# ------------------------------------------------------------------------ la configuración


def test_un_entorno_desconocido_no_se_trata_como_desarrollo() -> None:
    """Tratarlo como desarrollo es cómo se publica `/docs` en producción por una errata."""
    from swq_platform.shared.configuracion import desde_el_entorno

    with pytest.raises(ValueError, match="produccion"):
        desde_el_entorno("x", {"SWQ_ENTORNO": "prod"})


def test_la_configuracion_no_se_lee_al_importar() -> None:
    """Si se leyera, importar el paquete en una máquina sin entorno fallaría, y eso es lo
    que hace imposible correr una prueba de recolección sin base."""
    import importlib

    modulo = importlib.import_module("swq_platform.shared.configuracion")
    assert not hasattr(modulo, "CONFIG")


def test_la_app_de_ingesta_se_arma(motor: Engine) -> None:
    from swq_platform.ingest_api import crear

    with TestClient(crear(para_pruebas("ingest-api"), motor)) as cliente:
        assert cliente.get("/salud").json()["servicio"] == "ingest-api"
