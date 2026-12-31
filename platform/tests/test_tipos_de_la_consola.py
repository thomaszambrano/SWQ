"""La frontera entre el JSON de `ops-api` y los tipos de la consola, comprobada.

`console/src/ops/tipos.ts` describe a mano la forma de lo que contesta este servicio, y una
copia a mano se desincroniza el día que alguien agrega una columna al `select` de la cola.
Esta prueba es lo que impide que se desincronice en silencio: lee el TypeScript, le saca los
nombres de campo y los compara contra `model_fields` de los modelos de Pydantic.

No valida tipos —`string` contra `datetime` no dice nada útil— sino las dos cosas que sí
rompen una pantalla sin avisar:

1. **Los nombres.** Un campo de más en el TypeScript es una columna que la consola lee y
   `ops-api` no manda, o sea `undefined` en pantalla; uno de menos es un dato que el
   servidor ya calcula y la consola tira a la basura.
2. **Los nulos.** Un `string` donde el servidor manda `string | null` es el error del ADR
   016 escrito en el cliente: la ausencia de dato se pinta como dato.

Y de paso los vocabularios: las severidades salen del contrato, los estados y los códigos de
`db/enums.py`, y `formato.ts` tiene que saber nombrar las diez acciones de la auditoría. Si
mañana hay un estado nuevo, esta prueba lo cuenta antes que un operador.

Es una prueba de Python sobre un archivo de TypeScript a propósito: acá es donde se corre la
suite completa, y una guarda que vive en el otro lado de la frontera sólo se ejecuta cuando
alguien se acuerda de entrar a `console/`.
"""

from __future__ import annotations

import re
from enum import StrEnum
from pathlib import Path
from types import UnionType
from typing import Union, get_args, get_origin

import pytest
from pydantic import BaseModel

from swq_contracts import Severity
from swq_platform.db.enums import (
    ORDEN_DE_SEVERIDAD,
    AccionDeCaso,
    CodigoDeResolucion,
    EstadoDeCaso,
)
from swq_platform.ops_api import casos, identidad, indicadores

CONSOLA = Path(__file__).resolve().parents[2] / "console" / "src"
TIPOS = CONSOLA / "ops" / "tipos.ts"
FORMATO = CONSOLA / "formato.ts"


# ------------------------------------------------------------------ leer el TypeScript
#
# Un parser de verdad para TypeScript sería absurdo acá: lo que hace falta es sacar nombres
# de campo de un archivo que no tiene genéricos, ni funciones, ni uniones raras, porque es a
# propósito la parte más aburrida de la consola. Lo único que no se puede hacer con una
# expresión regular es el anidamiento —`Indicador` tiene cuatro objetos adentro— y por eso
# hay un recorrido de llaves y no un `re.findall`.


def _sin_comentarios(texto: str) -> str:
    sin_bloques = re.sub(r"/\*.*?\*/", "", texto, flags=re.DOTALL)
    return re.sub(r"//[^\n]*", "", sin_bloques)


FUENTE = _sin_comentarios(TIPOS.read_text(encoding="utf-8"))
FORMATO_FUENTE = _sin_comentarios(FORMATO.read_text(encoding="utf-8"))


def _entre_llaves(texto: str, apertura: int) -> str:
    """El texto entre la llave de `apertura` y la que la cierra, contando las de adentro."""
    profundidad = 0
    for indice in range(apertura, len(texto)):
        if texto[indice] == "{":
            profundidad += 1
        elif texto[indice] == "}":
            profundidad -= 1
            if profundidad == 0:
                return texto[apertura + 1 : indice]
    raise AssertionError("llave sin cerrar en los tipos de la consola")


def _miembros(bloque: str) -> dict[str, str]:
    """Los campos de un cuerpo de interfaz: nombre -> tipo, sin partir los anidados."""
    campos: dict[str, str] = {}
    profundidad = 0
    actual = ""

    def guardar(miembro: str) -> None:
        if coincidencia := re.match(r"\s*(\w+)\s*(\??)\s*:\s*(.+)", miembro, re.DOTALL):
            campos[coincidencia[1]] = coincidencia[3].strip()

    for caracter in bloque:
        if caracter in "{[":
            profundidad += 1
        elif caracter in "}]":
            profundidad -= 1
        if caracter == ";" and profundidad == 0:
            guardar(actual)
            actual = ""
            continue
        actual += caracter
    guardar(actual)  # el ultimo campo de un objeto en una sola linea no trae `;`
    return campos


def _interfaz(nombre: str) -> dict[str, str]:
    """Los campos de una interfaz, con los que hereda por `extends` incluidos."""
    patron = rf"export interface {nombre}\s*(?:extends\s+(\w+)\s*)?\{{"
    encontrado = re.search(patron, FUENTE)
    assert encontrado, f"no hay `export interface {nombre}` en {TIPOS}"
    propios = _miembros(_entre_llaves(FUENTE, encontrado.end() - 1))
    heredados = _interfaz(encontrado[1]) if encontrado[1] else {}
    return heredados | propios


def _anidado(interfaz: str, campo: str) -> dict[str, str]:
    """Los campos del objeto que un campo declara en línea, como `monitoring` en `Indicador`."""
    tipo = _interfaz(interfaz)[campo]
    assert tipo.startswith("{"), f"`{interfaz}.{campo}` no es un objeto en línea: {tipo}"
    return _miembros(_entre_llaves(tipo, 0))


def _lista(nombre: str) -> tuple[str, ...]:
    """Los valores de un `export const NOMBRE = [...] as const`."""
    encontrado = re.search(rf"export const {nombre} = \[(.*?)\] as const;", FUENTE, re.DOTALL)
    assert encontrado, f"no hay `export const {nombre}` en {TIPOS}"
    return tuple(re.findall(r'"([^"]+)"', encontrado[1]))


def _mapa(nombre: str) -> tuple[str, ...]:
    """Las claves de un `Record<string, string>` de `formato.ts`."""
    encontrado = re.search(rf"{nombre}: Record<[^>]+> = \{{", FORMATO_FUENTE)
    assert encontrado, f"no hay `{nombre}` en {FORMATO}"
    cuerpo = _entre_llaves(FORMATO_FUENTE, encontrado.end() - 1)
    return tuple(re.findall(r"(\w+):", cuerpo))


def _union(nombre: str) -> tuple[str, ...]:
    """Los valores de un `export type Nombre = "a" | "b"`."""
    encontrado = re.search(rf"export type {nombre} = ([^;]+);", FUENTE)
    assert encontrado, f"no hay `export type {nombre}` en {TIPOS}"
    return tuple(re.findall(r'"([^"]+)"', encontrado[1]))


def _acepta_nulo(anotacion: object) -> bool:
    if get_origin(anotacion) in (Union, UnionType):
        return type(None) in get_args(anotacion)
    return anotacion is type(None)


# ------------------------------------------------------------------------ los vocabularios


def test_las_severidades_son_las_del_contrato() -> None:
    """Las de la consola salen del contrato, no de lo que suene a severidad.

    Esta prueba nació encontrando `high` y `medium` en el TypeScript, que no existen en
    ningún lado: el contrato declara tres severidades y la consola había inventado cuatro,
    así que la mitad de la cola se habría pintado con una clase de CSS que no existe.
    """
    assert set(_lista("SEVERIDADES")) == {s.value for s in Severity}


def test_las_severidades_van_en_el_orden_de_la_cola() -> None:
    """De la peor a la menos grave, que es como la cola las devuelve (ADR 032)."""
    esperado = tuple(s.value for s in reversed(ORDEN_DE_SEVERIDAD))
    assert _lista("SEVERIDADES") == esperado


def test_los_estados_son_los_del_servidor() -> None:
    assert set(_lista("ESTADOS")) == {e.value for e in EstadoDeCaso}


def test_los_codigos_de_resolucion_son_los_del_servidor() -> None:
    assert set(_lista("CODIGOS_DE_RESOLUCION")) == {c.value for c in CodigoDeResolucion}


def test_las_agrupaciones_son_las_del_endpoint() -> None:
    assert set(_union("Agrupacion")) == {a.value for a in indicadores.Agrupacion}


@pytest.mark.parametrize(
    ("mapa", "vocabulario"),
    [
        ("ACCION_EN_PANTALLA", AccionDeCaso),
        ("CODIGO_EN_PANTALLA", CodigoDeResolucion),
        ("ESTADO_EN_PANTALLA", EstadoDeCaso),
    ],
)
def test_formato_sabe_nombrar_todo_el_vocabulario(mapa: str, vocabulario: type[StrEnum]) -> None:
    """La pantalla se lee en español, y los dos diccionarios de `formato.ts` tienen que
    cubrir el vocabulario entero: lo que falte sale como su verbo crudo en inglés, en medio
    de una auditoría que el operador está leyendo en su idioma."""
    claves = set(_mapa(mapa))
    assert {v.value for v in vocabulario} == claves


# -------------------------------------------------------------------------- los campos

PAREJAS: tuple[tuple[str, type[BaseModel]], ...] = (
    ("CasoEnLaCola", casos.CasoEnLaCola),
    ("Pagina", casos.Pagina),
    ("EventoDelCaso", casos.EventoDelCaso),
    ("ActividadDelCaso", casos.ActividadDelCaso),
    ("DetalleDelCaso", casos.DetalleDelCaso),
    ("Sesion", identidad.RespuestaDeSesion),
    ("Indicador", indicadores.Indicador),
    ("Indicadores", indicadores.Indicadores),
)
"""Cada interfaz del TypeScript con el modelo que la consola copia. `Sesion` se llama distinto
porque del lado del servidor es la respuesta de una ruta y del lado de la consola es lo que se
guarda en la cookie: el mismo JSON con dos oficios."""

ANIDADOS: tuple[tuple[str, str, type[BaseModel]], ...] = (
    ("Indicador", "monitoring", indicadores.Monitoreo),
    ("Indicador", "detection", indicadores.Deteccion),
    ("Indicador", "attention", indicadores.Atencion),
    ("Indicador", "confirmation", indicadores.Confirmacion),
    ("Indicadores", "window", indicadores.Ventana),
)
"""Los objetos que el TypeScript declara en línea y Pydantic declara como modelo aparte. La
diferencia es de estilo y no de JSON: agrupar cuatro campos en `monitoring` no justifica una
interfaz exportada que nadie nombra."""


@pytest.mark.parametrize(("interfaz", "modelo"), PAREJAS, ids=lambda v: getattr(v, "__name__", v))
def test_la_interfaz_tiene_los_mismos_campos_que_el_modelo(
    interfaz: str, modelo: type[BaseModel]
) -> None:
    de_mas = set(_interfaz(interfaz)) - set(modelo.model_fields)
    de_menos = set(modelo.model_fields) - set(_interfaz(interfaz))
    assert not de_mas, f"`{interfaz}` declara campos que {modelo.__name__} no manda: {de_mas}"
    assert not de_menos, f"`{interfaz}` ignora campos de {modelo.__name__}: {de_menos}"


@pytest.mark.parametrize(
    ("interfaz", "campo", "modelo"), ANIDADOS, ids=lambda v: getattr(v, "__name__", v)
)
def test_el_objeto_en_linea_tiene_los_mismos_campos(
    interfaz: str, campo: str, modelo: type[BaseModel]
) -> None:
    assert set(_anidado(interfaz, campo)) == set(modelo.model_fields)


def _nulos_del_modelo(modelo: type[BaseModel]) -> set[str]:
    return {n for n, c in modelo.model_fields.items() if _acepta_nulo(c.annotation)}


def _nulos_de_la_interfaz(campos: dict[str, str]) -> set[str]:
    return {n for n, t in campos.items() if "null" in re.split(r"\s*\|\s*", t)}


@pytest.mark.parametrize(("interfaz", "modelo"), PAREJAS, ids=lambda v: getattr(v, "__name__", v))
def test_lo_que_puede_venir_nulo_se_declara_nulo(interfaz: str, modelo: type[BaseModel]) -> None:
    """Un `| null` que falta es el ADR 016 roto en el cliente: la falta de dato pintada
    como dato. Uno que sobra es más barato —obliga a un `?? "—"` de más— pero igual miente
    sobre lo que el servidor garantiza."""
    assert _nulos_de_la_interfaz(_interfaz(interfaz)) == _nulos_del_modelo(modelo)


@pytest.mark.parametrize(
    ("interfaz", "campo", "modelo"), ANIDADOS, ids=lambda v: getattr(v, "__name__", v)
)
def test_lo_que_puede_venir_nulo_en_el_objeto_en_linea_se_declara_nulo(
    interfaz: str, campo: str, modelo: type[BaseModel]
) -> None:
    assert _nulos_de_la_interfaz(_anidado(interfaz, campo)) == _nulos_del_modelo(modelo)
