"""El reporte de una corrida, y la única manera de construirlo: `evaluar`.

Dos reglas del proyecto quedan acá como tipos, no como advertencias en un README:

- **Ninguna tasa viaja sin su cobertura** (ADR 016). `Tasa` no se puede construir sin el
  tiempo monitoreado, y al imprimirse muestra las dos versiones: sobre el denominador
  anotado y sobre el tiempo que el monitoreo estuvo confiable. La trampa que esto cierra es
  la del vehículo con la cámara tapada, que sin cobertura muestra cero incidentes por hora.
- **Un número de simulador no es un resultado de detección** (ADR 012). `procedencia` es
  obligatoria, `cuenta_como_resultado_de_deteccion` la responde, y el Markdown abre con un
  aviso imposible de no ver cuando la corrida no viene de un clip real.
"""

from pydantic import Field

from .corrida import Corrida, Procedencia
from .metricas import (
    TOLERANCIA_MS,
    Cobertura,
    ComparacionPerclos,
    Emparejamiento,
    Latencias,
    comparar_perclos,
    detecciones,
    emparejar,
    latencias,
    perdidas_de_rostro,
    por_hora,
    reconstruir_cobertura,
    transiciones,
)
from .referencia import Denominador, Modelo


def _num(valor: float, decimales: int = 1) -> str:
    """Formato con coma decimal, que es cómo se lee el reporte en español."""
    return f"{valor:.{decimales}f}".replace(".", ",")


def _pct(fraccion: float) -> str:
    return f"{_num(fraccion * 100)}%"


def _ms(valor: int | None) -> str:
    return "—" if valor is None else f"{valor} ms"


class Tasa(Modelo):
    """Una cuenta con los dos denominadores que hacen falta para leerla.

    No tiene un constructor que acepte sólo `por_hora`: la cobertura no es un adorno del
    reporte, es parte del número. Ver el encabezado del módulo.
    """

    cantidad: int = Field(ge=0)
    ms_denominador: int = Field(gt=0)
    ms_monitoreados: int = Field(ge=0)

    @property
    def por_hora(self) -> float | None:
        return por_hora(self.cantidad, self.ms_denominador)

    @property
    def por_hora_monitoreada(self) -> float | None:
        return por_hora(self.cantidad, self.ms_monitoreados)

    def __str__(self) -> str:
        sobre_todo = "—" if self.por_hora is None else f"{_num(self.por_hora, 2)}/h"
        if self.por_hora_monitoreada is None:
            return f"{self.cantidad} → {sobre_todo} · sin tiempo monitoreado: la tasa no dice nada"
        return (
            f"{self.cantidad} → {sobre_todo} · {_num(self.por_hora_monitoreada, 2)}/h monitoreada"
        )


class Reporte(Modelo):
    """Lo que sale de una corrida. Se construye con `evaluar`, no a mano."""

    clip_id: str
    procedencia: Procedencia
    detector_version: str
    thresholds_version: str
    fps: float
    duracion_ms: int
    tolerancia_ms: int
    denominador: Denominador
    ms_denominador: int
    cobertura: Cobertura
    falsas_alarmas: Tasa
    rostro_perdido: Tasa
    duplicados: int = Field(ge=0)
    latencia: Latencias
    perclos: ComparacionPerclos | None
    avisos: tuple[str, ...]

    @property
    def cuenta_como_resultado_de_deteccion(self) -> bool:
        """Sólo un clip real lo es. El ADR 012 no deja margen."""
        return self.procedencia is Procedencia.CLIP_REAL

    def a_json(self) -> str:
        return self.model_dump_json(indent=2)

    def a_markdown(self) -> str:
        lineas: list[str] = [f"# Corrida — `{self.clip_id}`", ""]

        if not self.cuenta_como_resultado_de_deteccion:
            lineas += [
                f"> **Esto no cuenta como resultado de detección.** Procedencia: "
                f"`{self.procedencia}` (ADR 012). Sirve para probar el camino del dato, "
                f"no la calidad del detector.",
                "",
            ]

        confiables = self.cobertura.ms_confiables
        lineas += [
            "| | |",
            "|---|---|",
            f"| Clip | {_num(self.duracion_ms / 1000)} s a {_num(self.fps)} fps |",
            f"| Detector | `{self.detector_version}` · umbrales `{self.thresholds_version}` |",
            f"| Procedencia | `{self.procedencia}` |",
            f"| Denominador | `{self.denominador}`, {_num(self.ms_denominador / 1000)} s |",
            f"| Cobertura | {_pct(self.cobertura.fraccion)} "
            f"({_num(confiables / 1000)} s confiables de {_num(self.duracion_ms / 1000)} s) |",
            f"| Cobertura laxa | {_pct(self.cobertura.fraccion_laxa)} "
            f"({_num(self.cobertura.ms_laxos / 1000)} s viendo, aunque dudando) |",
            f"| Tolerancia de emparejamiento | ±{self.tolerancia_ms} ms |",
            "",
            "## Tasas",
            "",
            "| Métrica | Cuenta y tasas |",
            "|---|---|",
            f"| Falsas alarmas | {self.falsas_alarmas} |",
            f"| Pérdidas de rostro | {self.rostro_perdido} |",
            "",
            "## Detección",
            "",
            "| | |",
            "|---|---|",
            f"| Episodios etiquetados | {self.latencia.episodios} |",
            f"| Detectados | {self.latencia.detectados}"
            + (
                ""
                if self.latencia.tasa_de_deteccion is None
                else f" ({_pct(self.latencia.tasa_de_deteccion)})"
            )
            + " |",
            f"| Perdidos | {self.latencia.perdidos} |",
            f"| Duplicados | {self.duplicados} |",
            f"| Latencia | mín {_ms(self.latencia.min_ms)} · p50 {_ms(self.latencia.p50_ms)}"
            f" · p95 {_ms(self.latencia.p95_ms)} · máx {_ms(self.latencia.max_ms)} |",
            "",
            "## PERCLOS contra referencia",
            "",
        ]

        if self.perclos is None:
            lineas.append("No comparado.")
        else:
            lineas += [
                "| | |",
                "|---|---|",
                f"| Ventanas | {self.perclos.ventanas} |",
                f"| Error absoluto medio | {_num(self.perclos.mae, 3)} |",
                f"| Sesgo | {_num(self.perclos.sesgo, 3)} |",
                f"| Error máximo | {_num(self.perclos.max_error, 3)} |",
            ]

        lineas += ["", "## Avisos", ""]
        lineas += [f"- {aviso}" for aviso in self.avisos] or ["Ninguno."]
        return "\n".join(lineas) + "\n"


def _avisos(corrida: Corrida, cobertura: Cobertura, emparejamiento: Emparejamiento) -> list[str]:
    anotacion = corrida.anotacion
    avisos: list[str] = []

    if not anotacion.permite_velocidad_de_apertura:
        avisos.append(
            f"el clip está a {_num(anotacion.fps)} fps: por debajo de 30 un parpadeo de 150 ms "
            "son dos cuadros y la velocidad de apertura del párpado no se puede medir "
            "(`HARDWARE.md` §2)"
        )
    if anotacion.perclos and not corrida.perclos_detector:
        avisos.append(
            "el clip trae PERCLOS de referencia y el detector no reportó ventanas: la "
            "comparación no se hizo, no es que haya salido bien"
        )
    if not anotacion.episodios:
        avisos.append(
            "el clip no tiene episodios etiquetados: sirve para medir falsas alarmas, no "
            "tasa de detección ni latencia"
        )
    if cobertura.fraccion < 0.8:
        avisos.append(
            f"cobertura de {_pct(cobertura.fraccion)}: las tasas se calculan sobre poco tiempo "
            "confiable, así que mueven poco y significan menos"
        )
    if cobertura.fraccion < 0.8 <= cobertura.fraccion_laxa:
        avisos.append(
            f"la cobertura laxa es {_pct(cobertura.fraccion_laxa)} contra "
            f"{_pct(cobertura.fraccion)} de la estricta: el detector estaba viendo casi todo el "
            "clip pero desconfiando de lo que veía (poca luz o poca confianza), que es un clip "
            "difícil y no una cámara tapada"
        )
    if anotacion.denominador is Denominador.CLIP_COMPLETO:
        avisos.append(
            "la anotación no dice cuánto tiempo el vehículo estuvo en movimiento, así que el "
            "denominador es el clip completo: las tasas incluyen el tiempo detenido y salen más "
            "bajas de lo que serían por hora conducida (ADR 016)"
        )
    if corrida.tolerancia_ms == TOLERANCIA_MS:
        avisos.append(
            f"la tolerancia de emparejamiento es la de por omisión (±{TOLERANCIA_MS} ms), que el "
            "ADR 019 eligió por orden de magnitud y no está medida: el número correcto sale de la "
            "dispersión entre dos etiquetadores (`acuerdo.comparar_anotaciones`), y hasta tenerlo "
            "la tasa de detección y la de falsas alarmas dependen de una constante elegida a ojo. "
            "`sensibilidad` dice cuánto decide esa constante en este clip"
        )
    if emparejamiento.duplicados:
        cuantos = len(emparejamiento.duplicados)
        avisos.append(
            f"{cuantos} evento{'s' if cuantos > 1 else ''} "
            f"{'cayeron' if cuantos > 1 else 'cayó'} dentro de un episodio ya emparejado: eso "
            "no es falsa alarma, es histéresis que el conductor sí escucha"
        )
    if len(anotacion.etiquetadores) < 2:
        avisos.append(
            f"{len(anotacion.etiquetadores)} etiquetador(es): sin un segundo etiquetado no hay "
            "acuerdo que medir, y la referencia es la opinión de una persona"
        )
    return avisos


def evaluar(corrida: Corrida) -> Reporte:
    """Calcula todas las métricas de una corrida. Es la única puerta de entrada al reporte."""
    anotacion = corrida.anotacion
    vistas = detecciones(corrida.eventos, corrida.inicio_del_clip, anotacion.duracion_ms)
    cambios = transiciones(corrida.eventos, corrida.inicio_del_clip)
    cobertura = reconstruir_cobertura(cambios, corrida.estado_inicial, anotacion.duracion_ms)
    emparejamiento = emparejar(anotacion, vistas, corrida.tolerancia_ms)

    comparacion = (
        comparar_perclos(anotacion.perclos, corrida.perclos_detector)
        if anotacion.perclos and corrida.perclos_detector
        else None
    )

    return Reporte(
        clip_id=anotacion.clip_id,
        procedencia=corrida.procedencia,
        detector_version=corrida.detector_version,
        thresholds_version=corrida.thresholds_version,
        fps=anotacion.fps,
        duracion_ms=anotacion.duracion_ms,
        tolerancia_ms=corrida.tolerancia_ms,
        denominador=anotacion.denominador,
        ms_denominador=anotacion.denominador_ms,
        cobertura=cobertura,
        falsas_alarmas=Tasa(
            cantidad=len(emparejamiento.falsos),
            ms_denominador=anotacion.denominador_ms,
            ms_monitoreados=cobertura.ms_confiables,
        ),
        rostro_perdido=Tasa(
            cantidad=perdidas_de_rostro(cambios),
            ms_denominador=anotacion.denominador_ms,
            ms_monitoreados=cobertura.ms_confiables,
        ),
        duplicados=len(emparejamiento.duplicados),
        latencia=latencias(emparejamiento),
        perclos=comparacion,
        avisos=tuple(_avisos(corrida, cobertura, emparejamiento)),
    )
