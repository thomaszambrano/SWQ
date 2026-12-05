"""El sobre: lo que hace confiable al sistema, no lo que describe al hecho.

Tres relojes, y ninguno sobra:

- `occurred_at` es la hora del equipo, y **va a estar mal**. Un Android en una cabina sin
  señal durante seis horas deriva, y alguien le cambia la hora a mano.
- `uptime_ms` es monótono desde el arranque. No dice qué hora era, pero no miente sobre
  el **orden**, que es lo que hace falta para reconstruir una secuencia.
- `received_at` es del servidor y es el único confiable. `clock_skew_ms` se calcula al
  ingerir, para poder corregir sin destruir el dato original.

El sobre **no lleva `driver_id`**. La identidad se afirma una vez, en `shift_start`, y el
servidor la resuelve desde el turno.
"""

import re
from typing import Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from .enums import Family, Severity
from .events import EventPayload

SCHEMA_VERSION: Literal["1.0"] = "1.0"

DEVICE_ID_PATTERN = r"^dev_[0-9a-f]{16}$"
"""La forma del identificador de equipo. Con nombre porque no la usa sólo el sobre: el
esquema del servidor la repite como restricción de la tabla `devices`, y escrita dos veces
se desincroniza."""

_VERSION = re.compile(r"^\d+\.\d+\.\d+$")


class Event(BaseModel):
    """Un evento completo: sobre más payload discriminado por `kind`."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal["1.0"] = SCHEMA_VERSION

    event_id: UUID
    """Llave de idempotencia. El servidor puede recibirlo diez veces y guardarlo una."""

    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    """Quién lo produjo. En el servidor NUNCA se toma de acá: sale de la credencial, y
    este campo se compara contra ella. Viaja en el payload sólo para poder auditar un
    equipo que afirma ser otro."""

    seq: int = Field(ge=0)
    """Secuencia monótona del equipo. Un hueco en `seq` es evidencia de pérdida, y sin
    esto la pérdida es invisible."""

    occurred_at: AwareDatetime
    uptime_ms: int = Field(ge=0)

    received_at: AwareDatetime | None = None
    clock_skew_ms: int | None = None

    detector_version: str = Field(pattern=_VERSION.pattern)
    thresholds_version: str = Field(pattern=_VERSION.pattern)
    """Los dos son obligatorios y con forma de versión. El mismo modelo con umbrales
    reafinados se comporta distinto, así que `detector_version` sola no alcanza: sin
    `thresholds_version` el histórico deja de ser comparable entre semanas."""

    family: Family
    severity: Severity

    shift_id: UUID | None = None
    trip_id: UUID | None = None
    episode_id: UUID | None = None
    """Agrupación **local** del equipo, para decidir si escala el pito sin conexión. Es
    distinta del caso del servidor, que agrupa entre equipos y lo asigna a una persona."""

    payload: EventPayload

    @property
    def kind(self) -> str:
        return str(self.payload.kind)

    @model_validator(mode="after")
    def _la_familia_corresponde_al_tipo(self) -> Self:
        esperada = type(self.payload).family
        if self.family is not esperada:
            raise ValueError(
                f"el sobre declara family={self.family} pero {self.kind} pertenece a {esperada}"
            )
        return self

    @model_validator(mode="after")
    def _el_identificador_es_uuid_v7(self) -> Self:
        if self.event_id.version != 7:
            raise ValueError(
                f"event_id debe ser UUIDv7 y es v{self.event_id.version}: "
                "v7 ordena por tiempo y no fragmenta el índice"
            )
        return self

    @model_validator(mode="after")
    def _un_viaje_vive_dentro_de_un_turno(self) -> Self:
        if self.trip_id is not None and self.shift_id is None:
            raise ValueError("trip_id sin shift_id: un viaje no existe fuera de un turno")
        return self

    @model_validator(mode="after")
    def _la_deriva_acompana_a_la_hora_del_servidor(self) -> Self:
        if (self.received_at is None) != (self.clock_skew_ms is None):
            raise ValueError(
                "received_at y clock_skew_ms se llenan juntos en la ingesta: "
                f"received_at={self.received_at}, clock_skew_ms={self.clock_skew_ms}"
            )
        return self
