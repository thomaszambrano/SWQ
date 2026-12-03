"""La anotación de referencia: lo que una persona marcó en el clip.

**Por qué no se reusan los tipos del contrato de eventos.** Un `prolonged_eye_closure` es
lo que el equipo *emitió*; un episodio de referencia es lo que una persona *vio*. Si la
referencia se escribiera con los tipos del contrato, cambiar el contrato reescribiría la
verdad contra la que medimos — y entonces una versión del detector podría "mejorar" porque
se movió la regla, no porque detecte mejor. El puente entre los dos mundos es
`KIND_ESPERADO`, que es explícito, está en un solo lugar y tiene prueba de totalidad.

La anotación también declara su propio **denominador**. Las falsas alarmas por hora se
miden sobre horas de conducción, no sobre horas de clip: si un clip tiene diez minutos con
el camión detenido en un patio, meterlos en el denominador baja la tasa sin que el detector
haya mejorado en nada. Cuando el clip no trae ese dato, el reporte dice que el denominador
es el clip completo, en vez de hacer como si fuera lo mismo.
"""

from enum import StrEnum
from itertools import pairwise
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from swq_contracts import DrowsinessLevel


class Modelo(BaseModel):
    """Base de todo lo de este paquete: congelado y sin campos extra.

    `extra="forbid"` por la misma razón que en el contrato: un campo de anotación que
    nadie lee es una etiqueta que alguien creyó que estaba midiendo algo.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)


class TipoEpisodio(StrEnum):
    """Lo que una persona puede marcar en un clip."""

    CIERRE_PROLONGADO = "cierre_prolongado"
    PERCLOS_ALTO = "perclos_alto"
    SOMNOLENCIA = "somnolencia"
    MIRADA_FUERA_DE_VIA = "mirada_fuera_de_via"


KIND_ESPERADO: dict[TipoEpisodio, str] = {
    TipoEpisodio.CIERRE_PROLONGADO: "prolonged_eye_closure",
    TipoEpisodio.PERCLOS_ALTO: "perclos_high",
    TipoEpisodio.SOMNOLENCIA: "drowsiness_detected",
    TipoEpisodio.MIRADA_FUERA_DE_VIA: "gaze_off_road",
}
"""Qué tipo de evento del contrato puede emparejar con cada tipo de episodio."""

DURACION_MINIMA_MS: dict[TipoEpisodio, int] = {
    TipoEpisodio.CIERRE_PROLONGADO: 300,
    TipoEpisodio.MIRADA_FUERA_DE_VIA: 200,
}
"""Mínimos que el contrato ya impone al evento correspondiente.

Un episodio de cierre de 200 ms no lo puede emparejar ningún evento legal —el contrato
exige `closure_ms >= 300`—, así que sería una pérdida garantizada por un error de
etiquetado. Vale más que falle la anotación que que el detector cargue con eso.
"""


class Denominador(StrEnum):
    """Sobre qué tiempo se divide una tasa."""

    CONDUCCION_ANOTADA = "conduccion_anotada"
    CLIP_COMPLETO = "clip_completo"


class Episodio(Modelo):
    """Un tramo del clip donde pasó algo que el detector debería ver."""

    tipo: TipoEpisodio
    inicio_ms: int = Field(ge=0)
    fin_ms: int = Field(gt=0)
    nivel: DrowsinessLevel | None = None
    """Sólo para somnolencia: es el único tipo donde la referencia afirma un nivel."""

    @property
    def duracion_ms(self) -> int:
        return self.fin_ms - self.inicio_ms

    @model_validator(mode="after")
    def _el_episodio_dura(self) -> Self:
        if self.fin_ms <= self.inicio_ms:
            raise ValueError(
                f"episodio {self.tipo} de {self.inicio_ms} a {self.fin_ms} ms no dura nada"
            )
        return self

    @model_validator(mode="after")
    def _dura_lo_que_el_contrato_exige(self) -> Self:
        minimo = DURACION_MINIMA_MS.get(self.tipo)
        if minimo is not None and self.duracion_ms < minimo:
            raise ValueError(
                f"episodio {self.tipo} de {self.duracion_ms} ms: el contrato no admite un "
                f"evento de menos de {minimo} ms, así que ningún detector legal puede "
                "emparejarlo. Es un error de etiquetado, no una pérdida del detector"
            )
        return self

    @model_validator(mode="after")
    def _el_nivel_va_solo_con_somnolencia(self) -> Self:
        toca = self.tipo is TipoEpisodio.SOMNOLENCIA
        if toca != (self.nivel is not None):
            raise ValueError(
                f"nivel={self.nivel} con tipo={self.tipo}: el nivel es de la somnolencia "
                "inferida y de ningún otro tipo"
            )
        if self.nivel is DrowsinessLevel.ALERT:
            raise ValueError(
                "un episodio de somnolencia con nivel=alert es un conductor despierto: "
                "el contrato tampoco lo admite como detección"
            )
        return self


class VentanaPerclos(Modelo):
    """Un valor de PERCLOS sobre una ventana, con la ventana incluida.

    El número solo no significa nada: 0,25 en 30 s y 0,25 en 300 s son hechos distintos.
    Es la misma razón por la que el evento `perclos_high` lleva su `window_s`.
    """

    inicio_ms: int = Field(ge=0)
    fin_ms: int = Field(gt=0)
    valor: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _la_ventana_dura(self) -> Self:
        if self.fin_ms <= self.inicio_ms:
            raise ValueError(f"ventana de PERCLOS de {self.inicio_ms} a {self.fin_ms} ms vacía")
        return self


def _ordenados_y_sin_solape(tramos: list[tuple[int, int]], que: str) -> None:
    for (ini, fin), (ini_sig, _) in pairwise(tramos):
        if ini_sig < ini:
            raise ValueError(f"{que} fuera de orden: {ini_sig} ms viene después de {ini} ms")
        if ini_sig < fin:
            raise ValueError(
                f"{que} se solapan: uno termina en {fin} ms y el siguiente empieza en "
                f"{ini_sig} ms. Dos marcas del mismo hecho se cuentan dos veces"
            )


class Anotacion(Modelo):
    """Un clip etiquetado. Es la verdad contra la que se mide una corrida."""

    clip_id: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9][a-z0-9._-]*$")
    fps: float = Field(gt=0.0, le=240.0)
    duracion_ms: int = Field(ge=1_000)
    conduccion_ms: int | None = Field(default=None, ge=0)
    """Tiempo con el vehículo en movimiento. Sin esto el denominador es el clip completo."""

    episodios: tuple[Episodio, ...] = ()
    perclos: tuple[VentanaPerclos, ...] = ()
    """PERCLOS de referencia, si el clip lo trae. Es contra esto que se compara el detector."""

    etiquetadores: tuple[str, ...] = Field(default=(), max_length=8)
    """Quiénes etiquetaron. Con dos o más se puede medir el acuerdo; con uno, no."""

    @property
    def denominador(self) -> Denominador:
        if self.conduccion_ms is None:
            return Denominador.CLIP_COMPLETO
        return Denominador.CONDUCCION_ANOTADA

    @property
    def denominador_ms(self) -> int:
        return self.duracion_ms if self.conduccion_ms is None else self.conduccion_ms

    @property
    def permite_velocidad_de_apertura(self) -> bool:
        """A menos de 30 fps un parpadeo de 150 ms son dos cuadros.

        La velocidad de apertura del párpado es media métrica del ADR 009, y a 15 fps no se
        puede medir. El clip sirve para otras cosas; el reporte tiene que decirlo.
        """
        return self.fps >= 30.0

    def episodios_de(self, tipo: TipoEpisodio) -> tuple[Episodio, ...]:
        return tuple(e for e in self.episodios if e.tipo is tipo)

    @model_validator(mode="after")
    def _todo_cabe_en_el_clip(self) -> Self:
        for episodio in self.episodios:
            if episodio.fin_ms > self.duracion_ms:
                raise ValueError(
                    f"episodio {episodio.tipo} termina en {episodio.fin_ms} ms y el clip dura "
                    f"{self.duracion_ms} ms"
                )
        for ventana in self.perclos:
            if ventana.fin_ms > self.duracion_ms:
                raise ValueError(
                    f"ventana de PERCLOS termina en {ventana.fin_ms} ms y el clip dura "
                    f"{self.duracion_ms} ms"
                )
        return self

    @model_validator(mode="after")
    def _conducir_cabe_en_el_clip(self) -> Self:
        if self.conduccion_ms is not None and self.conduccion_ms > self.duracion_ms:
            raise ValueError(
                f"conduccion_ms={self.conduccion_ms} mayor que la duración del clip "
                f"({self.duracion_ms} ms)"
            )
        return self

    @model_validator(mode="after")
    def _las_marcas_no_se_pisan(self) -> Self:
        for tipo in TipoEpisodio:
            tramos = [(e.inicio_ms, e.fin_ms) for e in self.episodios_de(tipo)]
            _ordenados_y_sin_solape(tramos, f"episodios de {tipo}")
        ventanas = [(v.inicio_ms, v.fin_ms) for v in self.perclos]
        _ordenados_y_sin_solape(ventanas, "ventanas de PERCLOS")
        return self
