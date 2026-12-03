"""Cómo vive una corrida en disco, y cómo se vuelve a leer.

Una corrida es una carpeta con tres archivos, y la separación no es cosmética:

    corrida/
      corrida.json      el manifiesto: de dónde salió el stream y con qué versión
      anotacion.json    lo que vio una persona
      eventos.ndjson    lo que emitió el equipo, una línea por evento, sin tocar

`eventos.ndjson` se lee con `parse` del contrato, el mismo que usa la ingesta. No hay un
lector propio del arnés: si el arnés aceptara un evento que la ingesta rechaza, el arnés
estaría midiendo un stream que en producción nunca llega.

Un `UnknownEvent` —un tipo que este contrato no conoce— **detiene la carga.** En la ingesta
se conserva crudo, porque ahí la alternativa es perder el evento de un equipo más nuevo. Acá
la alternativa es medir un clip con una parte del stream invisible, y una tasa de detección
calculada sobre un stream incompleto es peor que un error.

Las tres piezas se guardan por separado porque tienen dueños distintos: la anotación la
produce una persona y se puede volver a etiquetar sin tocar los eventos; los eventos los
produce el equipo (o el simulador) y son el dato que no se edita nunca.
"""

import json
from pathlib import Path

from pydantic import ValidationError

from swq_contracts import Event, UnknownEvent, parse

from .corrida import Corrida
from .referencia import Anotacion

MANIFIESTO = "corrida.json"
ANOTACION = "anotacion.json"
EVENTOS = "eventos.ndjson"


class CorridaInvalida(Exception):
    """La carpeta no es una corrida que se pueda medir. El mensaje dice qué archivo y por qué."""


def _leer(carpeta: Path, nombre: str) -> str:
    archivo = carpeta / nombre
    if not archivo.is_file():
        raise CorridaInvalida(
            f"falta `{nombre}` en {carpeta}: una corrida son los tres archivos "
            f"`{MANIFIESTO}`, `{ANOTACION}` y `{EVENTOS}`"
        )
    return archivo.read_text(encoding="utf-8")


def cargar_eventos(texto: str) -> tuple[Event, ...]:
    """Una línea por evento, validada con el lector del contrato.

    Las líneas en blanco se ignoran —un archivo que termina en salto de línea es lo normal—
    pero cualquier otra cosa explota con el número de línea.
    """
    eventos: list[Event] = []
    for numero, linea in enumerate(texto.splitlines(), start=1):
        if not linea.strip():
            continue
        try:
            evento = parse(linea)
        except (ValidationError, json.JSONDecodeError) as error:
            raise CorridaInvalida(f"`{EVENTOS}` línea {numero}: {error}") from error
        if isinstance(evento, UnknownEvent):
            raise CorridaInvalida(
                f"`{EVENTOS}` línea {numero}: el tipo `{evento.kind}` no existe en este "
                "contrato. La ingesta lo conserva crudo porque ahí perderlo es peor; acá "
                "medir el clip sin él daría una tasa calculada sobre un stream incompleto"
            )
        eventos.append(evento)
    return tuple(eventos)


def cargar_corrida(carpeta: Path) -> Corrida:
    """Lee una carpeta de corrida. Falla con el archivo y el motivo, nunca a medias."""
    manifiesto_crudo = _leer(carpeta, MANIFIESTO)
    try:
        manifiesto: dict[str, object] = json.loads(manifiesto_crudo)
    except json.JSONDecodeError as error:
        raise CorridaInvalida(f"`{MANIFIESTO}` no es JSON: {error}") from error

    sobran = {"anotacion", "eventos"} & manifiesto.keys()
    if sobran:
        raise CorridaInvalida(
            f"`{MANIFIESTO}` trae {sorted(sobran)}: esas piezas van en sus propios archivos "
            f"(`{ANOTACION}` y `{EVENTOS}`) para que se puedan reemplazar por separado"
        )

    anotacion_cruda = _leer(carpeta, ANOTACION)
    try:
        anotacion = Anotacion.model_validate_json(anotacion_cruda)
    except ValidationError as error:
        raise CorridaInvalida(f"`{ANOTACION}`: {error}") from error

    eventos = cargar_eventos(_leer(carpeta, EVENTOS))

    try:
        return Corrida.model_validate({**manifiesto, "anotacion": anotacion, "eventos": eventos})
    except ValidationError as error:
        raise CorridaInvalida(f"la corrida de {carpeta} no es consistente: {error}") from error


def guardar_corrida(corrida: Corrida, carpeta: Path) -> None:
    """Escribe las tres piezas. Sirve para fijar una corrida de regresión en el repositorio."""
    carpeta.mkdir(parents=True, exist_ok=True)
    manifiesto = corrida.model_dump(mode="json", exclude={"anotacion", "eventos"})
    (carpeta / MANIFIESTO).write_text(
        json.dumps(manifiesto, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (carpeta / ANOTACION).write_text(
        corrida.anotacion.model_dump_json(indent=2) + "\n", encoding="utf-8"
    )
    (carpeta / EVENTOS).write_text(
        "".join(evento.model_dump_json() + "\n" for evento in corrida.eventos), encoding="utf-8"
    )


def cargar_anotacion(archivo: Path) -> Anotacion:
    """Un etiquetado solo, para comparar dos entre sí sin necesitar los eventos."""
    try:
        return Anotacion.model_validate_json(archivo.read_text(encoding="utf-8"))
    except (ValidationError, json.JSONDecodeError) as error:
        raise CorridaInvalida(f"`{archivo}`: {error}") from error
    except OSError as error:
        raise CorridaInvalida(f"no se pudo leer `{archivo}`: {error}") from error
