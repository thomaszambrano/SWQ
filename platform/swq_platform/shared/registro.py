"""El registro: una línea de JSON por evento, con el identificador de petición pegado.

**JSON y no texto** porque nadie lee estos logs con los ojos: los lee un `where` sobre un
campo. Un formato legible obliga a que el día de la investigación alguien escriba una
expresión regular contra un mensaje que cambió de redacción hace dos semanas. Fuera de
producción sale texto, porque ahí sí los lee una persona mientras programa.

**El identificador de petición no se pasa, se pega.** Lo pone un filtro leyendo el
`ContextVar` de `peticion.py`, así que `log.info("evento aceptado")` desde cualquier
profundidad ya sale con su `request_id`. Un parámetro habría que acordarse de pasarlo, y
el día que no se pase es justo el del error raro.

**Lo que no entra acá:** el payload de un evento, el `driver_ref`, un `Authorization`.
El registro se replica, se exporta y lo lee más gente que la base; un dato personal que
entra a un log sale de todo control, y la Ley 1581 no distingue entre una tabla y una
línea de texto. Lo que sí entra es el `device_id`, que identifica un aparato de la flota.
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

from .configuracion import Configuracion
from .peticion import actual

CAMPOS_PROPIOS = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "taskName",
        "thread",
        "threadName",
    }
)
"""Los atributos que `logging` pone en cada registro. Lo que **no** está acá lo puso quien
llamó, con `extra=`, y por eso se copia al JSON: así `log.info(..., extra={"eventos": 12})`
sale como un campo y no como parte del mensaje."""


class FiltroDePeticion(logging.Filter):
    """Pega el identificador de la petición en curso. Filtro y no formateador porque un
    filtro corre también cuando el destino es otro —un archivo, una prueba— y lo que no
    puede perderse es el identificador."""

    def filter(self, record: logging.LogRecord) -> bool:
        peticion = actual()
        record.request_id = peticion.id
        if peticion.cliente is not None:
            record.client_request_id = peticion.cliente
        return True


class FormatoJSON(logging.Formatter):
    """Una línea de JSON por registro, con el servicio adentro."""

    def __init__(self, servicio: str, version: str) -> None:
        super().__init__()
        self.servicio = servicio
        self.version = version

    def format(self, record: logging.LogRecord) -> str:
        linea: dict[str, Any] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "nivel": record.levelname,
            "servicio": self.servicio,
            "version": self.version,
            "logger": record.name,
            "mensaje": record.getMessage(),
        }
        if record.exc_info:
            linea["excepcion"] = self.formatException(record.exc_info)
        linea.update(
            {
                clave: valor
                for clave, valor in record.__dict__.items()
                if clave not in CAMPOS_PROPIOS and not clave.startswith("_")
            }
        )
        return json.dumps(linea, ensure_ascii=False, default=str)


FORMATO_LEGIBLE = "%(levelname)-7s %(request_id).8s %(name)s · %(message)s"


def configurar(config: Configuracion) -> None:
    """Deja el registro del proceso listo. Se llama al crear la aplicación, una vez.

    Reemplaza los manejadores en vez de agregar uno: llamarla dos veces —una prueba que
    crea dos aplicaciones— duplicaría cada línea, y una línea duplicada en un registro es
    un incidente contado dos veces.
    """
    salida = logging.StreamHandler(sys.stdout)
    salida.addFilter(FiltroDePeticion())
    salida.setFormatter(
        FormatoJSON(config.servicio, config.version)
        if config.entorno.es_produccion
        else logging.Formatter(FORMATO_LEGIBLE)
    )

    raiz = logging.getLogger()
    for anterior in list(raiz.handlers):
        raiz.removeHandler(anterior)
    raiz.addHandler(salida)
    raiz.setLevel(config.nivel_de_registro)

    # uvicorn trae sus propios manejadores y escribe el mismo acceso dos veces si se los
    # deja. El de acceso además sobra: lo que hace falta de cada petición lo escribe
    # `app.py`, con el identificador puesto.
    for ruidoso in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(ruidoso)
        logger.handlers.clear()
        logger.propagate = True
    logging.getLogger("uvicorn.access").disabled = True
