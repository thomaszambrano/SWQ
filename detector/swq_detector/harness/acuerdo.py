"""El acuerdo entre dos etiquetados del mismo clip.

Esto no mide al detector: mide a la referencia. Y hace falta por una razón concreta: la
tolerancia de emparejamiento del ADR 019 —1.500 ms— está elegida por orden de magnitud, no
medida. El único argumento honesto para fijarla es la dispersión con la que dos personas
marcan el mismo hecho, que es justo lo que sale de acá (`tolerancia_sugerida_ms`).

El segundo uso es más incómodo y por eso importa: si dos personas no coinciden en qué fue un
episodio, la tasa de detección contra cualquiera de los dos etiquetados tiene esa
incertidumbre por debajo, y publicarla sin decirlo es publicar la opinión de quien etiquetó.

**La regla de emparejamiento acá es otra que en `metricas.py`, a propósito.** Allá se comparan
eventos del equipo contra tramos de una persona, y lo que importa es el instante en que el
evento llegó. Acá se comparan dos tramos, y lo que importa es cuánto se pisan: un episodio de
10,0 a 11,0 s y otro de 10,5 a 14,0 s no son la misma marca aunque empiecen cerca.
"""

from itertools import product
from math import ceil
from typing import Self

from pydantic import Field, model_validator

from .metricas import percentil
from .referencia import Anotacion, Episodio, Modelo, TipoEpisodio

SOLAPE_MINIMO = 0.30
"""Cuánto se tienen que pisar dos tramos para ser la misma marca, en IoU temporal.

0,3 es permisivo a propósito: el desacuerdo que interesa medir es *de cuánto*, así que un
umbral exigente lo esconde convirtiendo pares discrepantes en marcas sueltas.
"""

PARES_MINIMOS = 5
"""Debajo de esto no se sugiere tolerancia: cinco pares no son una distribución."""


def iou(a: Episodio, b: Episodio) -> float:
    """Intersección sobre unión temporal. 0 si no se pisan."""
    interseccion = min(a.fin_ms, b.fin_ms) - max(a.inicio_ms, b.inicio_ms)
    if interseccion <= 0:
        return 0.0
    return interseccion / (a.duracion_ms + b.duracion_ms - interseccion)


class Par(Modelo):
    """Dos marcas que son el mismo hecho, con su desacuerdo medido."""

    tipo: TipoEpisodio
    inicio_a_ms: int
    inicio_b_ms: int
    iou: float = Field(gt=0.0, le=1.0)
    nivel_distinto: bool = False
    """Sólo puede ser cierto en somnolencia: es el único tipo que afirma un nivel."""

    @property
    def desfase_inicio_ms(self) -> int:
        """Con signo: positivo si el segundo etiquetador marcó más tarde."""
        return self.inicio_b_ms - self.inicio_a_ms


class Acuerdo(Modelo):
    """Lo que dos etiquetados del mismo clip tienen en común, y lo que no."""

    clip_id: str
    etiquetadores: tuple[str, str]
    pares: tuple[Par, ...]
    solo_en_a: tuple[Episodio, ...]
    solo_en_b: tuple[Episodio, ...]
    solape_minimo: float = Field(gt=0.0, le=1.0)

    @property
    def total(self) -> int:
        return len(self.pares) + len(self.solo_en_a) + len(self.solo_en_b)

    @property
    def jaccard(self) -> float | None:
        """Episodios en común sobre episodios marcados por alguno. `None` si nadie marcó nada."""
        return None if self.total == 0 else len(self.pares) / self.total

    @property
    def iou_medio(self) -> float | None:
        return None if not self.pares else sum(p.iou for p in self.pares) / len(self.pares)

    @property
    def desfases_ms(self) -> tuple[int, ...]:
        return tuple(p.desfase_inicio_ms for p in self.pares)

    @property
    def desfase_p95_ms(self) -> int | None:
        """Percentil 95 del desfase **absoluto** de inicio entre los dos etiquetados."""
        if not self.pares:
            return None
        return percentil([abs(d) for d in self.desfases_ms], 0.95)

    @property
    def niveles_distintos(self) -> int:
        return sum(1 for p in self.pares if p.nivel_distinto)

    @property
    def tolerancia_sugerida_ms(self) -> int | None:
        """El p95 del desfase redondeado hacia arriba a 100 ms, o `None` si hay pocos pares.

        Es el número con el que debería reemplazarse la tolerancia por omisión del ADR 019.
        No se calcula con cuatro pares porque un p95 sobre cuatro valores es el máximo.
        """
        p95 = self.desfase_p95_ms
        if p95 is None or len(self.pares) < PARES_MINIMOS:
            return None
        return ceil(p95 / 100) * 100

    def pares_de(self, tipo: TipoEpisodio) -> tuple[Par, ...]:
        return tuple(p for p in self.pares if p.tipo is tipo)

    @model_validator(mode="after")
    def _los_etiquetadores_son_dos_personas(self) -> Self:
        if self.etiquetadores[0] == self.etiquetadores[1]:
            raise ValueError(
                f"los dos etiquetados dicen ser de {self.etiquetadores[0]}: comparar un "
                "etiquetado consigo mismo da acuerdo perfecto y no mide nada"
            )
        return self

    def a_markdown(self) -> str:
        sugerida = self.tolerancia_sugerida_ms
        lineas = [
            f"# Acuerdo entre etiquetadores — `{self.clip_id}`",
            "",
            f"`{self.etiquetadores[0]}` contra `{self.etiquetadores[1]}`, solape mínimo "
            f"{_opcional(self.solape_minimo, 2)} de IoU.",
            "",
            "| | |",
            "|---|---|",
            f"| Episodios en común | {len(self.pares)} de {self.total} |",
            f"| Sólo en el primero | {len(self.solo_en_a)} |",
            f"| Sólo en el segundo | {len(self.solo_en_b)} |",
            f"| Jaccard | {_opcional(self.jaccard, 3)} |",
            f"| IoU medio de los pares | {_opcional(self.iou_medio, 3)} |",
            f"| Desfase de inicio (p95 absoluto) | {_ms(self.desfase_p95_ms)} |",
            f"| Niveles de somnolencia distintos | {self.niveles_distintos} |",
            "",
        ]
        if sugerida is None:
            lineas.append(
                f"Con {len(self.pares)} pares no se sugiere tolerancia: hacen falta "
                f"{PARES_MINIMOS}. La tolerancia del ADR 019 sigue siendo la por omisión, "
                "elegida por orden de magnitud."
            )
        else:
            lineas.append(
                f"**Tolerancia sugerida: {sugerida} ms** (p95 del desfase, redondeado a 100 ms). "
                "Es el número con el que se cierra la decisión abierta del ADR 019."
            )
        return "\n".join(lineas) + "\n"


def _opcional(valor: float | None, decimales: int) -> str:
    return "—" if valor is None else f"{valor:.{decimales}f}".replace(".", ",")


def _ms(valor: int | None) -> str:
    return "—" if valor is None else f"{valor} ms"


def comparar_anotaciones(
    a: Anotacion, b: Anotacion, solape_minimo: float = SOLAPE_MINIMO
) -> Acuerdo:
    """Empareja las marcas de dos etiquetados del mismo clip por solape, el mejor primero.

    Falla si los dos etiquetados no son del mismo clip con los mismos metadatos. Comparar
    anotaciones de clips distintos, o del mismo clip recortado distinto, da un desacuerdo que
    no es desacuerdo entre personas.
    """
    if a.clip_id != b.clip_id:
        raise ValueError(
            f"un etiquetado es de `{a.clip_id}` y el otro de `{b.clip_id}`: el desacuerdo "
            "entre dos clips distintos no mide a nadie"
        )
    if (a.duracion_ms, a.fps) != (b.duracion_ms, b.fps):
        raise ValueError(
            f"`{a.clip_id}` aparece con {a.duracion_ms} ms a {a.fps} fps en un etiquetado y "
            f"{b.duracion_ms} ms a {b.fps} fps en el otro: no es el mismo archivo"
        )

    etiquetadores = (_quien(a, "primer"), _quien(b, "segundo"))
    pares: list[Par] = []
    tomados_a: set[tuple[TipoEpisodio, int]] = set()
    tomados_b: set[tuple[TipoEpisodio, int]] = set()

    for tipo in TipoEpisodio:
        de_a, de_b = a.episodios_de(tipo), b.episodios_de(tipo)
        candidatos = [
            (iou(uno, otro), i, j)
            for (i, uno), (j, otro) in product(enumerate(de_a), enumerate(de_b))
        ]
        # El mejor solape primero; los empates se rompen por orden en el clip para que el
        # resultado no dependa del orden en que salieron los candidatos.
        for solape, i, j in sorted(candidatos, key=lambda c: (-c[0], c[1], c[2])):
            if solape < solape_minimo or (tipo, i) in tomados_a or (tipo, j) in tomados_b:
                continue
            tomados_a.add((tipo, i))
            tomados_b.add((tipo, j))
            pares.append(
                Par(
                    tipo=tipo,
                    inicio_a_ms=de_a[i].inicio_ms,
                    inicio_b_ms=de_b[j].inicio_ms,
                    iou=solape,
                    nivel_distinto=de_a[i].nivel is not de_b[j].nivel,
                )
            )

    return Acuerdo(
        clip_id=a.clip_id,
        etiquetadores=etiquetadores,
        pares=tuple(sorted(pares, key=lambda p: p.inicio_a_ms)),
        solo_en_a=_sueltos(a, tomados_a),
        solo_en_b=_sueltos(b, tomados_b),
        solape_minimo=solape_minimo,
    )


def _sueltos(anotacion: Anotacion, tomados: set[tuple[TipoEpisodio, int]]) -> tuple[Episodio, ...]:
    """Las marcas que nadie del otro lado reclamó, en orden de clip."""
    sueltos = [
        episodio
        for tipo in TipoEpisodio
        for i, episodio in enumerate(anotacion.episodios_de(tipo))
        if (tipo, i) not in tomados
    ]
    return tuple(sorted(sueltos, key=lambda e: (e.inicio_ms, e.tipo)))


def _quien(anotacion: Anotacion, cual: str) -> str:
    if len(anotacion.etiquetadores) != 1:
        raise ValueError(
            f"el {cual} etiquetado declara {len(anotacion.etiquetadores)} etiquetadores: para "
            "medir acuerdo cada archivo tiene que ser el trabajo de una sola persona"
        )
    return anotacion.etiquetadores[0]
