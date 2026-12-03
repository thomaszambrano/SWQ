"""Una corrida: todo lo que hace falta para que un número sea comparable con otro.

Existe para que las métricas no se puedan calcular con piezas que no corresponden entre
sí. Pasar una anotación y una lista de eventos por separado a cinco funciones invita a
medir el clip A con los eventos del clip B, o a mezclar dos versiones del detector en una
misma tasa — y ninguna de las dos cosas se nota mirando el resultado.

Las verificaciones de acá son hostiles a propósito (ADR 012). El arnés lee archivos, no una
red: un hueco en `seq`, un reloj que contradice al monótono o dos versiones del detector en
la misma corrida son bugs del productor del stream, y tienen que explotar acá en vez de
convertirse en una métrica con mejor pinta.
"""

from enum import StrEnum
from typing import Self

from pydantic import AwareDatetime, Field, model_validator

from swq_contracts import Event, MonitoringState

from .metricas import TOLERANCIA_MS
from .referencia import Anotacion, Modelo, VentanaPerclos


class Procedencia(StrEnum):
    """De dónde salió el stream de eventos. Decide si el número cuenta como resultado.

    El ADR 012 lo dice sin matices: **ningún número que salga del simulador cuenta como
    resultado de detección.** El simulador prueba el camino del dato —outbox, reintentos,
    reloj desfasado—, no la calidad del detector. Que la procedencia sea un campo
    obligatorio es lo que impide que un reporte de simulador se cite como resultado seis
    meses después, cuando nadie recuerde de dónde salió.
    """

    CLIP_REAL = "clip_real"
    SIMULADOR = "simulador"
    SINTETICO = "sintetico"


_VERSION = r"^\d+\.\d+\.\d+$"


class Corrida(Modelo):
    """Un clip anotado, el stream que produjo, y con qué versión se produjo."""

    anotacion: Anotacion
    eventos: tuple[Event, ...]
    inicio_del_clip: AwareDatetime
    """Qué hora de pared corresponde a t=0 del clip. Es el ancla de todos los offsets."""

    procedencia: Procedencia
    detector_version: str = Field(pattern=_VERSION)
    thresholds_version: str = Field(pattern=_VERSION)
    estado_inicial: MonitoringState = MonitoringState.ACTIVE
    perclos_detector: tuple[VentanaPerclos, ...] = ()
    tolerancia_ms: int = Field(default=TOLERANCIA_MS, ge=0, le=10_000)

    @model_validator(mode="after")
    def _un_clip_es_un_equipo(self) -> Self:
        equipos = {evento.device_id for evento in self.eventos}
        if len(equipos) > 1:
            raise ValueError(
                f"la corrida mezcla eventos de {len(equipos)} equipos: {sorted(equipos)}. "
                "Un clip lo graba una cámara"
            )
        return self

    @model_validator(mode="after")
    def _las_versiones_son_las_declaradas(self) -> Self:
        for evento in self.eventos:
            if (evento.detector_version, evento.thresholds_version) != (
                self.detector_version,
                self.thresholds_version,
            ):
                raise ValueError(
                    f"el evento {evento.event_id} dice detector {evento.detector_version} / "
                    f"umbrales {evento.thresholds_version}, y la corrida dice "
                    f"{self.detector_version} / {self.thresholds_version}: una tasa que mezcla "
                    "dos versiones no se puede comparar con ninguna de las dos"
                )
        return self

    @model_validator(mode="after")
    def _la_secuencia_no_tiene_huecos(self) -> Self:
        """Un hueco en `seq` es evidencia de pérdida, y acá no hay red que culpar."""
        secuencias = [evento.seq for evento in self.eventos]
        if secuencias != sorted(secuencias):
            raise ValueError(f"los eventos no vienen ordenados por seq: {secuencias}")
        esperado = list(range(secuencias[0], secuencias[0] + len(secuencias))) if secuencias else []
        if secuencias != esperado:
            faltan = sorted(set(esperado) - set(secuencias))
            raise ValueError(
                f"faltan los seq {faltan}: el arnés lee un archivo completo, así que un hueco "
                "es un evento perdido antes de guardarlo, no una pérdida de red"
            )
        return self

    @model_validator(mode="after")
    def _el_reloj_de_pared_no_contradice_al_monotono(self) -> Self:
        """Los dos relojes tienen que ordenar igual.

        `occurred_at` puede estar corrido —es el reloj del equipo y el ADR del sobre dice que
        va a estar mal—, pero en una reproducción de clip el orden que da tiene que coincidir
        con el de `uptime_ms`, que es monótono. Si no coinciden, los offsets que calcula el
        arnés no describen el clip. El modo de reloj desfasado del simulador se prueba contra
        la ingesta, no contra las métricas.
        """
        for anterior, siguiente in zip(self.eventos, self.eventos[1:], strict=False):
            if siguiente.uptime_ms < anterior.uptime_ms:
                raise ValueError(
                    f"uptime_ms baja de {anterior.uptime_ms} a {siguiente.uptime_ms} entre "
                    f"seq {anterior.seq} y {siguiente.seq}: el reloj monótono no retrocede"
                )
            if siguiente.occurred_at < anterior.occurred_at:
                raise ValueError(
                    f"occurred_at retrocede entre seq {anterior.seq} y {siguiente.seq} mientras "
                    "uptime_ms avanza: el reloj del equipo contradice al monótono, y los offsets "
                    "del arnés saldrían de ese reloj"
                )
        return self
