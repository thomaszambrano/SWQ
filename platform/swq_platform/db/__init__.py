"""El esquema de datos del servidor y sus migraciones.

Tres cosas distintas con tres ciclos de vida distintos, que en el sistema anterior estaban
aplastadas en una tabla de posiciones y un log de estados:

- **el evento** es inmutable y se guarda para siempre; llega con su llave de idempotencia
  puesta por el equipo (UUIDv7) y nunca se actualiza,
- **el caso** es lo que alguien atiende y cierra, y por lo tanto cambia de estado,
- **la telemetría** es cruda, voluminosa y de retención corta.

El idioma del esquema es inglés y el de los identificadores de Python es español, como
decidió `ARQUITECTURA.md` §4.2: las tablas y columnas viajan a la consola y al contrato, y
el código de alrededor lo lee gente que trabaja en español.
"""

from .base import METADATOS, Modelo
from .dsn import SinBaseDeDatos, con_base, dsn, dsn_de_superusuario, para_sqlalchemy
from .enums import AccionDeCaso, CodigoDeResolucion, EstadoDeCaso, TemaDeOutbox
from .modelos import (
    ActividadDeCaso,
    Caso,
    Conductor,
    Equipo,
    Evento,
    EventoDesconocido,
    MuestraDeTelemetria,
    Outbox,
    SaludDeEquipo,
    TipoDeEvento,
    Turno,
    Vehiculo,
    Viaje,
    VistaDelCaso,
)

__all__ = [
    "METADATOS",
    "AccionDeCaso",
    "ActividadDeCaso",
    "Caso",
    "CodigoDeResolucion",
    "Conductor",
    "Equipo",
    "EstadoDeCaso",
    "Evento",
    "EventoDesconocido",
    "Modelo",
    "MuestraDeTelemetria",
    "Outbox",
    "SaludDeEquipo",
    "SinBaseDeDatos",
    "TemaDeOutbox",
    "TipoDeEvento",
    "Turno",
    "Vehiculo",
    "Viaje",
    "VistaDelCaso",
    "con_base",
    "dsn",
    "dsn_de_superusuario",
    "para_sqlalchemy",
]
