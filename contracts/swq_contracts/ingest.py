"""La regla de compatibilidad que no se puede equivocar: un tipo desconocido se guarda crudo.

Va a haber equipos con firmware más nuevo que el servidor y al revés. Si el servidor
descarta lo que no entiende, la evidencia de un siniestro se pierde por una diferencia de
versión — y eso se descubre el día que un abogado la pide.

La distinción fina, que es la que importa:

- **Tipo desconocido** → se guarda crudo, íntegro, y se reporta. Es un equipo del futuro.
- **Tipo conocido con datos inválidos** → se rechaza. Es un bug, y tragárselo lo esconde.

Confundir las dos cosas es cómo "tolerante a versiones" se convierte en "no valida nada".

Un tipo nuevo puede traer además una **familia** nueva, y ese caso también se conserva: si
no, el argumento para poner `family` en el sobre —que un servidor viejo pueda clasificar y
contar lo que no entiende— se cae justo en el caso que más lo necesita. `severity` sí queda
estricta: sin severidad conocida el servidor no puede priorizar, así que una severidad
inventada es un bug del equipo, no una versión más nueva.
"""

import json
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from .envelope import Event

_TIPO_DESCONOCIDO = ("payload", "union_tag_invalid")
"""El tag de la unión discriminada no existe en este contrato: un tipo del futuro."""

_FAMILIA_DESCONOCIDA = ("family", "enum")
"""Sólo se tolera acompañando a la anterior; sola, es un equipo mal configurado."""


@dataclass(frozen=True, slots=True)
class UnknownEvent:
    """Un evento de un tipo que este contrato no conoce, conservado tal como llegó."""

    kind: str
    family: str | None
    event_id: str | None
    device_id: str | None
    raw_json: str
    """El texto original, sin reserializar. Es la única forma de garantizar que no se
    perdió ni se cambió nada: una vuelta por dict y de vuelta a JSON ya reordena claves
    y normaliza números."""

    def payload(self) -> dict[str, Any]:
        datos: dict[str, Any] = json.loads(self.raw_json)
        return datos


def parse(raw: str) -> Event | UnknownEvent:
    """Valida un evento, o lo conserva crudo si su tipo no existe en este contrato.

    Lanza `ValidationError` para cualquier otro problema, incluido un tipo conocido con
    datos inválidos.
    """
    datos: dict[str, Any] = json.loads(raw)
    try:
        return Event.model_validate(datos)
    except ValidationError as error:
        if not _solo_falla_por_tipo_desconocido(error):
            raise
        payload = datos.get("payload")
        kind = payload.get("kind") if isinstance(payload, dict) else None
        return UnknownEvent(
            kind=str(kind),
            family=_texto(datos.get("family")),
            event_id=_texto(datos.get("event_id")),
            device_id=_texto(datos.get("device_id")),
            raw_json=raw,
        )


def _solo_falla_por_tipo_desconocido(error: ValidationError) -> bool:
    """Cierto sólo si falló el tag del payload y, como máximo, también la familia.

    Se compara el conjunto exacto de fallas en vez de buscar una: cualquier otra falla
    —un campo faltante en el sobre, una hora sin zona— significa que el evento está mal
    más allá de ser nuevo, y eso se rechaza.
    """
    fallas = {(_campo(falla["loc"]), falla["type"]) for falla in error.errors()}
    return _TIPO_DESCONOCIDO in fallas and not fallas - {_TIPO_DESCONOCIDO, _FAMILIA_DESCONOCIDA}


def _campo(loc: tuple[int | str, ...]) -> str:
    return str(loc[0]) if loc else ""


def _texto(valor: object) -> str | None:
    return valor if isinstance(valor, str) else None
