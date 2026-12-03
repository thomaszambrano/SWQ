"""Cuánto se mueven las cifras cuando se mueve la tolerancia del ADR 019.

**Esto no mide la tolerancia correcta.** Ese número sale de la dispersión entre dos
etiquetadores (`acuerdo.comparar_anotaciones`) y hasta que haya clips doblemente etiquetados
no existe. Lo que esto mide es otra cosa, y es la que se puede medir hoy: **cuánto importa
la constante.** Si entre ±500 y ±3000 ms la tasa de detección no se mueve, la deuda del ADR
019 es contable y puede esperar; si se mueve veinte puntos, la cifra que publicamos es en
buena parte una decisión de la constante y no del detector.

La diferencia entre las dos preguntas es la que separa una deuda declarada de una deuda
medida. El reporte de `evaluar` ya avisa que la tolerancia está sin medir; lo que no podía
decir es si eso importaba.

**El barrido habla de esta corrida, no del mundo.** Cada punto reusa el mismo stream y el
mismo etiquetado, así que lo que describe es la distribución de latencias que ese stream
tiene. Sobre una corrida de simulador con latencia fija, el barrido describe el libreto: hay
un escalón donde la tolerancia cruza la latencia y nada más. Eso sirve para verificar que el
emparejador responde como debe, y no para concluir nada sobre un detector.
"""

from itertools import pairwise

from pydantic import Field

from .corrida import Corrida
from .metricas import TOLERANCIA_MS, detecciones, emparejar
from .referencia import Modelo

# `_num` y `_pct` son del reporte a propósito: el formato de un porcentaje se decide en un
# solo lugar, o dos salidas del mismo arnés escriben el mismo número de dos maneras.
from .reporte import _num, _pct

TOLERANCIAS: tuple[int, ...] = (250, 500, 1_000, TOLERANCIA_MS, 3_000, 5_000)
"""El barrido por omisión: medio orden de magnitud a cada lado de la constante vigente.

El tope es 5 s porque `Corrida.tolerancia_ms` no admite más de 10 s, y porque una tolerancia
de más de cinco segundos ya no empareja un evento con un episodio: empareja un evento con el
minuto en que pasó.
"""

SALTO_QUE_IMPORTA = 0.05
"""Cinco puntos de tasa de detección entre dos tolerancias vecinas del barrido.

Elegido como umbral de aviso, no como verdad: por debajo de eso la constante no decide la
cifra, por encima sí. Es un número a ojo para avisar sobre otro número a ojo, y queda dicho.
"""


class Punto(Modelo):
    """Las cuentas del emparejamiento a una tolerancia. Todo lo demás no depende de ella."""

    tolerancia_ms: int = Field(ge=0, le=10_000)
    detectados: int = Field(ge=0)
    perdidos: int = Field(ge=0)
    duplicados: int = Field(ge=0)
    falsos: int = Field(ge=0)

    @property
    def episodios(self) -> int:
        return self.detectados + self.perdidos

    @property
    def tasa_de_deteccion(self) -> float | None:
        return None if not self.episodios else self.detectados / self.episodios


class Sensibilidad(Modelo):
    """El barrido completo sobre una corrida, con la tolerancia vigente marcada."""

    clip_id: str
    vigente_ms: int
    puntos: tuple[Punto, ...] = Field(min_length=2)

    @property
    def recorrido(self) -> float | None:
        """Cuánto se mueve la tasa de detección de punta a punta, en fracción."""
        tasas = [p.tasa_de_deteccion for p in self.puntos if p.tasa_de_deteccion is not None]
        return None if not tasas else max(tasas) - min(tasas)

    @property
    def salto_maximo(self) -> float | None:
        """El mayor salto entre dos tolerancias **vecinas**. Es donde está el escalón."""
        tasas = [p.tasa_de_deteccion for p in self.puntos]
        saltos = [
            abs(dos - uno) for uno, dos in pairwise(tasas) if uno is not None and dos is not None
        ]
        return None if not saltos else max(saltos)

    @property
    def la_constante_decide_la_cifra(self) -> bool:
        """Si mover la tolerancia dentro del barrido mueve la tasa más de lo tolerable."""
        return self.salto_maximo is not None and self.salto_maximo >= SALTO_QUE_IMPORTA

    def a_markdown(self) -> str:
        lineas = [
            f"# Sensibilidad a la tolerancia — `{self.clip_id}`",
            "",
            "> **Esto no mide la tolerancia correcta**, que sale del acuerdo entre dos "
            "etiquetadores (ADR 019). Mide cuánto cambian las cifras si la constante cambia.",
            "",
            "| Tolerancia | Detectados | Perdidos | Duplicados | Falsos | Tasa |",
            "|---|---|---|---|---|---|",
        ]
        for punto in self.puntos:
            marca = " ←" if punto.tolerancia_ms == self.vigente_ms else ""
            tasa = "—" if punto.tasa_de_deteccion is None else _pct(punto.tasa_de_deteccion)
            lineas.append(
                f"| ±{punto.tolerancia_ms} ms{marca} | {punto.detectados} | {punto.perdidos} "
                f"| {punto.duplicados} | {punto.falsos} | {tasa} |"
            )
        lineas += ["", "## Lectura", ""]
        if self.recorrido is None:
            lineas.append(
                "- el clip no tiene episodios etiquetados: la tolerancia no decide ninguna "
                "tasa de detección acá, sólo cuántos eventos quedan como falsos"
            )
        elif self.la_constante_decide_la_cifra:
            assert self.salto_maximo is not None
            lineas.append(
                f"- **la constante decide la cifra**: entre dos tolerancias vecinas del "
                f"barrido la tasa de detección salta {_num(self.salto_maximo * 100)} puntos, y "
                f"de punta a punta se mueve {_num((self.recorrido or 0) * 100)}. Publicar una "
                "tasa de este clip es publicar en parte la elección de ±"
                f"{self.vigente_ms} ms"
            )
        else:
            lineas.append(
                f"- la constante no decide la cifra en este clip: la tasa se mueve "
                f"{_num((self.recorrido or 0) * 100)} puntos en todo el barrido, así que la "
                "deuda del ADR 019 es contable y puede esperar a los clips doblemente "
                "etiquetados"
            )
        lineas.append(
            "- el barrido describe la distribución de latencias de **esta** corrida. Sobre un "
            "stream de simulador con latencia fija describe el libreto, no un detector"
        )
        return "\n".join(lineas) + "\n"


def barrido(corrida: Corrida, tolerancias: tuple[int, ...] = TOLERANCIAS) -> Sensibilidad:
    """Vuelve a emparejar el mismo stream a cada tolerancia, sin recalcular lo que no cambia.

    La cobertura, el PERCLOS y las pérdidas de rostro no dependen de la tolerancia, así que
    no se tocan: lo único que se rehace es el emparejamiento, que es lo que el ADR 019 define.
    """
    if len(set(tolerancias)) < 2:
        raise ValueError("un barrido necesita al menos dos tolerancias distintas")

    vistas = detecciones(corrida.eventos, corrida.inicio_del_clip, corrida.anotacion.duracion_ms)
    puntos = []
    for tolerancia in sorted(set(tolerancias)):
        emparejamiento = emparejar(corrida.anotacion, vistas, tolerancia)
        puntos.append(
            Punto(
                tolerancia_ms=tolerancia,
                detectados=len(emparejamiento.detectados),
                perdidos=len(emparejamiento.perdidos),
                duplicados=len(emparejamiento.duplicados),
                falsos=len(emparejamiento.falsos),
            )
        )
    return Sensibilidad(
        clip_id=corrida.anotacion.clip_id,
        vigente_ms=corrida.tolerancia_ms,
        puntos=tuple(puntos),
    )
