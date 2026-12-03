"""Exportación del JSON Schema, que es de donde salen los tipos de TypeScript y Kotlin.

Pydantic es la fuente de verdad; el JSON Schema es el intermediario. Se versiona en el
repositorio y CI falla si el archivo guardado no coincide con lo que generan los modelos:
así un cambio al contrato no puede entrar sin que el esquema y los tipos se muevan con él.
"""

import json
from pathlib import Path
from typing import Any

from .envelope import SCHEMA_VERSION, Event

RUTA_ESQUEMA = Path(__file__).resolve().parent.parent / "schema" / "event.schema.json"

_ID_BASE = "https://swq.co/schema/event"


def generar() -> dict[str, Any]:
    esquema: dict[str, Any] = Event.model_json_schema(mode="serialization")
    esquema["$id"] = f"{_ID_BASE}/{SCHEMA_VERSION}.json"
    esquema["title"] = "SwqEvent"
    return esquema


def serializar() -> str:
    """Texto canónico: claves ordenadas y salto final, para que el diff sea estable."""
    return json.dumps(generar(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def escribir(ruta: Path | None = None) -> Path:
    destino = RUTA_ESQUEMA if ruta is None else ruta
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(serializar(), encoding="utf-8")
    return destino


def main() -> int:
    print(escribir())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
