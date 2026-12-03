"""Pruebas de conformidad del contrato contra el corpus dorado.

Los archivos de `golden/` **son** la especificación. No se generan desde los modelos a
propósito: si se generaran, estas pruebas sólo probarían el generador, y un cambio
accidental en un modelo se propagaría sin que nada lo notara. Escritos a mano, un cambio
que rompa el contrato tiene que romper un archivo, y romper un archivo es visible en el
diff.

Las mismas tres carpetas las van a leer las pruebas de TypeScript y de Kotlin. Es lo que
hace que «los tres lenguajes compilan contra el mismo contrato» sea una afirmación
verificable y no una intención.
"""

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from swq_contracts import PAYLOADS, Event, UnknownEvent, parse
from swq_contracts.schema import serializar

GOLDEN = Path(__file__).resolve().parent.parent / "golden"

ESQUEMA = Path(__file__).resolve().parent.parent / "schema" / "event.schema.json"


def _archivos(carpeta: str) -> list[Path]:
    rutas = sorted((GOLDEN / carpeta).glob("*.json"))
    assert rutas, f"golden/{carpeta} está vacía: una carpeta vacía pasa todas las pruebas"
    return rutas


def _ident(ruta: Path) -> str:
    return ruta.stem


VALIDOS = _archivos("validos")
INVALIDOS = _archivos("invalidos")
DESCONOCIDOS = _archivos("desconocidos")


# -----------------------------------------------------------------------------
# Válidos
# -----------------------------------------------------------------------------


@pytest.mark.parametrize("ruta", VALIDOS, ids=_ident)
def test_un_evento_valido_se_acepta(ruta: Path) -> None:
    evento = parse(ruta.read_text(encoding="utf-8"))
    assert isinstance(evento, Event), f"{ruta.name} debería validar y no lo hizo"


@pytest.mark.parametrize("ruta", VALIDOS, ids=_ident)
def test_la_vuelta_completa_no_pierde_nada(ruta: Path) -> None:
    """Serializar y volver a validar tiene que dar el mismo objeto.

    Si una conversión de ida y vuelta cambia algo, el servidor está guardando algo
    distinto de lo que el equipo envió, y eso convierte la evidencia en opinión.
    """
    original = Event.model_validate_json(ruta.read_text(encoding="utf-8"))
    devuelta = Event.model_validate_json(original.model_dump_json())
    assert devuelta == original


@pytest.mark.parametrize("ruta", VALIDOS, ids=_ident)
def test_el_payload_declara_la_familia_del_sobre(ruta: Path) -> None:
    evento = Event.model_validate_json(ruta.read_text(encoding="utf-8"))
    assert evento.family is type(evento.payload).family


def test_el_corpus_valido_cubre_los_diecisiete_tipos() -> None:
    """Un tipo sin ejemplo válido es un tipo sin probar.

    Esta es la prueba que impide que agregar un tipo al contrato sea gratis: quien lo
    agregue tiene que escribir el ejemplo, y escribir el ejemplo es donde se descubre
    que el tipo no estaba bien pensado.
    """
    declarados = {str(payload.model_fields["kind"].default) for payload in PAYLOADS}
    cubiertos = {
        Event.model_validate_json(ruta.read_text(encoding="utf-8")).kind for ruta in VALIDOS
    }
    assert declarados - cubiertos == set(), "tipos del contrato sin ejemplo válido"
    assert cubiertos - declarados == set(), "ejemplos de tipos que el contrato no declara"


# -----------------------------------------------------------------------------
# Inválidos
# -----------------------------------------------------------------------------


@pytest.mark.parametrize("ruta", INVALIDOS, ids=_ident)
def test_un_evento_invalido_se_rechaza(ruta: Path) -> None:
    """Cada archivo trae su propio `motivo`, que es la razón por la que debe fallar.

    Se afirma `ValidationError` y no «algo falla»: un `KeyError` o un `TypeError` acá
    serían un bug del contrato disfrazado de prueba en verde.
    """
    caso: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    assert caso.get("motivo"), f"{ruta.name} no dice por qué debería fallar"
    with pytest.raises(ValidationError):
        Event.model_validate(caso["evento"])


@pytest.mark.parametrize("ruta", INVALIDOS, ids=_ident)
def test_un_tipo_conocido_con_datos_malos_no_se_guarda_crudo(ruta: Path) -> None:
    """La distinción fina de `ingest.parse`, probada por el lado que importa.

    Un tipo conocido con datos inválidos tiene que **estallar**, no degradarse a
    `UnknownEvent`. Si se degradara, «tolerante a versiones» pasaría a significar «no
    valida nada», y los eventos con bugs entrarían silenciosamente a la base.
    """
    caso: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    with pytest.raises(ValidationError):
        parse(json.dumps(caso["evento"]))


# -----------------------------------------------------------------------------
# Desconocidos
# -----------------------------------------------------------------------------


@pytest.mark.parametrize("ruta", DESCONOCIDOS, ids=_ident)
def test_un_tipo_desconocido_se_conserva_intacto(ruta: Path) -> None:
    caso: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    crudo = json.dumps(caso["evento"])

    evento = parse(crudo)

    assert isinstance(evento, UnknownEvent), f"{ruta.name} debería conservarse, no validar"
    assert evento.raw_json == crudo, "el texto original se modificó al conservarlo"
    assert evento.payload() == caso["evento"]
    assert evento.kind == caso["evento"]["payload"]["kind"]
    assert evento.event_id == caso["evento"]["event_id"]
    assert evento.device_id == caso["evento"]["device_id"]


@pytest.mark.parametrize("ruta", DESCONOCIDOS, ids=_ident)
def test_lo_conservado_no_es_un_tipo_que_el_contrato_conoce(ruta: Path) -> None:
    """Si un «desconocido» fuera conocido, esta carpeta probaría lo contrario de lo que cree."""
    caso: dict[str, Any] = json.loads(ruta.read_text(encoding="utf-8"))
    declarados = {str(payload.model_fields["kind"].default) for payload in PAYLOADS}
    assert caso["evento"]["payload"]["kind"] not in declarados


# -----------------------------------------------------------------------------
# El esquema versionado
# -----------------------------------------------------------------------------


def test_el_esquema_guardado_coincide_con_los_modelos() -> None:
    """De acá salen los tipos de TypeScript y Kotlin.

    Si el archivo versionado se desincroniza de los modelos, los tres lenguajes dejan de
    hablar del mismo contrato mientras CI sigue en verde. Para arreglarlo:
    `uv run python -m swq_contracts.schema`.
    """
    assert ESQUEMA.exists(), f"falta {ESQUEMA}: corré `python -m swq_contracts.schema`"
    assert ESQUEMA.read_text(encoding="utf-8") == serializar(), (
        "el esquema versionado no coincide con los modelos; "
        "regeneralo con `uv run python -m swq_contracts.schema`"
    )
