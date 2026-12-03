"""De lo que una persona marcó en el video a la anotación que mide el arnés.

**El etiquetador marca lo que vio, no lo que el detector debería concluir.** Marca tramos
con el ojo cerrado y tramos con la mirada fuera de la vía; no marca "microsueño", no marca
"PERCLOS 0,31" y no marca un nivel de somnolencia mirando la cara. Las tres cosas son
conclusiones, y una referencia hecha de conclusiones mide qué tan parecido es el detector a
la intuición del etiquetador, que no es lo que queremos saber (ADR 022).

Lo que sale de acá se deriva de las marcas por regla:

- un **episodio de cierre prolongado** es un cierre que duró más que el umbral declarado,
- las **ventanas de PERCLOS** son la fracción de tiempo con el ojo cerrado dentro de cada
  ventana, calculada de los mismos cierres y sólo dentro de los tramos donde el etiquetador
  dice haberlos marcado todos,
- la **somnolencia** no se deriva de nada: entra sólo con una fuente externa declarada
  —el KSS que el conductor se autoevaluó, o la etiqueta del dataset— y el convertidor se
  niega a construirla sin esa fuente.

La hoja de marcas es el artefacto durable y es lo que se versiona: `anotacion.json` se
regenera de ella, como la corrida fija se regenera de su `Fidelidad`. Así el umbral con el
que se derivaron los episodios queda escrito al lado de los episodios, en vez de ser una
constante que alguien eligió una vez y nadie vuelve a ver.
"""

from collections.abc import Iterable
from pathlib import Path
from typing import Self

from pydantic import Field, ValidationError, model_validator

from swq_contracts import DrowsinessLevel

from .referencia import (
    DURACION_MINIMA_MS,
    Anotacion,
    Episodio,
    Modelo,
    TipoEpisodio,
    VentanaPerclos,
)

UMBRAL_CIERRE_MS = 800
"""Desde cuándo un cierre es un episodio que el detector tiene que ver.

`ARQUITECTURA.md` §1: el rango que importa para microsueño empieza en 800 ms, no en los 3 o
4 segundos del sistema anterior. Por debajo hay parpadeos largos, que son señal para la
inferencia y no episodios que valga la pena perseguir. Es un valor por omisión: la hoja de
marcas puede declarar otro, y entonces el otro queda escrito al lado de los episodios.
"""

REAPERTURA_MINIMA_MS = 100
"""Debajo de esto, el ojo no se abrió: parpadeó el párpado contra la cámara.

Un ciclo completo de parpadeo dura entre 100 y 150 ms —es el número que el propio contrato
cita para fijar el mínimo de `closure_ms`—, así que un hueco más corto que eso entre dos
cierres no puede ser una reapertura real. Sin esta regla, un cierre de 1,4 s con un cuadro
de ruido en el medio se parte en dos cierres de 700 ms y deja de ser un episodio.
"""

UMBRAL_MIRADA_MS = 2_000
"""Desde cuándo una mirada fuera de la vía es un episodio que el detector tiene que ver.

Un vistazo al espejo o al tablero dura menos de un segundo y es conducción normal; un DMS
que alerta por eso es un DMS que el conductor apaga. El reglamento europeo de ADDW pone el
aviso obligatorio alrededor de los 3 s, así que 2 s deja margen por debajo de lo exigido sin
meterse con los vistazos. Está elegido por orden de magnitud, igual que el umbral de cierre,
y por eso viaja en la hoja: el día que haya con qué medirlo, se cambia ahí.

La alternativa —que el etiquetador decida cuáles vistazos "cuentan"— mete la regla de
producto adentro de la referencia, y entonces ya no se puede medir si la regla era buena.
"""

VENTANA_PERCLOS_S = 60
"""La ventana de PERCLOS por omisión, de las dos que admite el contrato (30 o 60 s)."""

TIPOS_DE_MARCA = ("conduccion", "cierre", "mirada", "perclos", "somnolencia")
"""Lo que se puede escribir en la primera columna de la hoja. Ver `docs/ETIQUETADO.md`."""


class EtiquetadoInvalido(Exception):
    """La hoja de marcas no se puede convertir en una anotación, y por qué."""


class Cierre(Modelo):
    """Un tramo con los dos ojos cerrados, visto por una persona.

    No es un episodio: un parpadeo largo también es un cierre. Qué cierre se vuelve
    episodio lo decide el umbral, y eso pasa después.
    """

    inicio_ms: int = Field(ge=0)
    fin_ms: int = Field(gt=0)

    @property
    def duracion_ms(self) -> int:
        return self.fin_ms - self.inicio_ms

    @model_validator(mode="after")
    def _el_cierre_dura(self) -> Self:
        if self.fin_ms <= self.inicio_ms:
            raise ValueError(f"cierre de {self.inicio_ms} a {self.fin_ms} ms no dura nada")
        return self


class Tramo(Modelo):
    """Un intervalo del clip con una propiedad: se conducía, o acá se marcó todo."""

    inicio_ms: int = Field(ge=0)
    fin_ms: int = Field(gt=0)

    @property
    def duracion_ms(self) -> int:
        return self.fin_ms - self.inicio_ms

    @model_validator(mode="after")
    def _el_tramo_dura(self) -> Self:
        if self.fin_ms <= self.inicio_ms:
            raise ValueError(f"tramo de {self.inicio_ms} a {self.fin_ms} ms no dura nada")
        return self


class Hoja(Modelo):
    """Lo que una persona marcó en un clip, antes de derivar nada.

    Es el artefacto que se versiona. La anotación se regenera de acá, así que el umbral y
    la ventana con los que se derivó viajan con las marcas y no en el código.
    """

    clip_id: str
    fps: float = Field(gt=0.0, le=240.0)
    duracion_ms: int = Field(ge=1_000)
    etiquetador: str = Field(min_length=1, max_length=64)
    umbral_cierre_ms: int = Field(default=UMBRAL_CIERRE_MS, ge=300, le=60_000)
    umbral_mirada_ms: int = Field(default=UMBRAL_MIRADA_MS, ge=200, le=60_000)
    ventana_perclos_s: int = Field(default=VENTANA_PERCLOS_S, ge=10, le=300)
    fuente_somnolencia: str | None = None
    """De dónde salió el nivel de somnolencia. Sin esto no se admite ninguna marca de ese tipo."""

    conduccion: tuple[Tramo, ...] = ()
    cierres: tuple[Cierre, ...] = ()
    miradas: tuple[Tramo, ...] = ()
    tramos_perclos: tuple[Tramo, ...] = ()
    """Dónde el etiquetador afirma haber marcado **todos** los cierres."""

    somnolencia: tuple[tuple[Tramo, DrowsinessLevel], ...] = ()

    @property
    def conduccion_ms(self) -> int | None:
        """`None` cuando nadie marcó conducción: el denominador es el clip completo."""
        if not self.conduccion:
            return None
        return sum(tramo.duracion_ms for tramo in self.conduccion)

    @model_validator(mode="after")
    def _la_somnolencia_necesita_una_fuente(self) -> Self:
        if self.somnolencia and not self.fuente_somnolencia:
            raise ValueError(
                "hay marcas de somnolencia sin `fuente_somnolencia`: el nivel es una "
                "inferencia y nadie lo ve en la cara de un video (ADR 022). Declará de "
                "dónde salió —el KSS autoevaluado, la etiqueta del dataset— o borrá las marcas"
            )
        return self

    @model_validator(mode="after")
    def _todo_cabe_en_el_clip(self) -> Self:
        fines = (
            [t.fin_ms for t in self.conduccion]
            + [c.fin_ms for c in self.cierres]
            + [t.fin_ms for t in self.miradas]
            + [t.fin_ms for t in self.tramos_perclos]
            + [t.fin_ms for t, _ in self.somnolencia]
        )
        if fines and max(fines) > self.duracion_ms:
            raise ValueError(
                f"hay una marca que termina en {max(fines)} ms y el clip dura {self.duracion_ms} ms"
            )
        return self


def unir_cierres(cierres: Iterable[Cierre], reapertura_minima_ms: int) -> tuple[Cierre, ...]:
    """Dos cierres separados por menos que una reapertura real son el mismo cierre."""
    unidos: list[Cierre] = []
    for cierre in sorted(cierres, key=lambda c: c.inicio_ms):
        if unidos and cierre.inicio_ms - unidos[-1].fin_ms < reapertura_minima_ms:
            previo = unidos.pop()
            unidos.append(
                Cierre(inicio_ms=previo.inicio_ms, fin_ms=max(previo.fin_ms, cierre.fin_ms))
            )
            continue
        unidos.append(cierre)
    return tuple(unidos)


def episodios_de_cierre(cierres: Iterable[Cierre], umbral_ms: int) -> tuple[Episodio, ...]:
    """Los cierres que duraron más que el umbral, como episodios de referencia."""
    minimo = DURACION_MINIMA_MS[TipoEpisodio.CIERRE_PROLONGADO]
    if umbral_ms < minimo:
        raise EtiquetadoInvalido(
            f"umbral de {umbral_ms} ms: el contrato no admite un `prolonged_eye_closure` de "
            f"menos de {minimo} ms, así que esos episodios serían pérdidas garantizadas"
        )
    return tuple(
        Episodio(
            tipo=TipoEpisodio.CIERRE_PROLONGADO,
            inicio_ms=cierre.inicio_ms,
            fin_ms=cierre.fin_ms,
        )
        for cierre in cierres
        if cierre.duracion_ms >= umbral_ms
    )


def episodios_de_mirada(miradas: Iterable[Tramo], umbral_ms: int) -> tuple[Episodio, ...]:
    """Las miradas fuera de la vía que duraron más que el umbral. Las cortas son vistazos."""
    minimo = DURACION_MINIMA_MS[TipoEpisodio.MIRADA_FUERA_DE_VIA]
    if umbral_ms < minimo:
        raise EtiquetadoInvalido(
            f"umbral de {umbral_ms} ms: el contrato no admite un `gaze_off_road` de menos de "
            f"{minimo} ms, así que esos episodios serían pérdidas garantizadas"
        )
    return tuple(
        Episodio(
            tipo=TipoEpisodio.MIRADA_FUERA_DE_VIA,
            inicio_ms=tramo.inicio_ms,
            fin_ms=tramo.fin_ms,
        )
        for tramo in miradas
        if tramo.duracion_ms >= umbral_ms
    )


def perclos_de_cierres(
    cierres: Iterable[Cierre], tramos: Iterable[Tramo], ventana_s: int
) -> tuple[VentanaPerclos, ...]:
    """La fracción de tiempo con el ojo cerrado, ventana por ventana.

    Las ventanas sólo se emiten **dentro de los tramos donde el etiquetado es exhaustivo**.
    Fuera de ellos un PERCLOS de 0,0 no significa "no cerró los ojos" sino "nadie miró", y
    las dos cosas se parecen demasiado en una tabla como para dejarlas iguales.

    Una ventana incompleta al final de un tramo se descarta: un PERCLOS sobre 12 s y uno
    sobre 60 s no son comparables, y el arnés compara rejilla contra rejilla.
    """
    ventana_ms = ventana_s * 1_000
    unidos = unir_cierres(cierres, 0)  # pegados, sólo para no contar dos veces un solape
    ventanas: list[VentanaPerclos] = []
    for tramo in sorted(tramos, key=lambda t: t.inicio_ms):
        inicio = tramo.inicio_ms
        while inicio + ventana_ms <= tramo.fin_ms:
            fin = inicio + ventana_ms
            cerrado = sum(
                max(0, min(cierre.fin_ms, fin) - max(cierre.inicio_ms, inicio)) for cierre in unidos
            )
            ventanas.append(
                VentanaPerclos(inicio_ms=inicio, fin_ms=fin, valor=cerrado / ventana_ms)
            )
            inicio = fin
    return tuple(ventanas)


def anotacion_de_hoja(hoja: Hoja, *, reapertura_minima_ms: int = REAPERTURA_MINIMA_MS) -> Anotacion:
    """La anotación que mide el arnés, derivada de las marcas por regla y nada más."""
    cierres = unir_cierres(hoja.cierres, reapertura_minima_ms)
    episodios = [
        *episodios_de_cierre(cierres, hoja.umbral_cierre_ms),
        *episodios_de_mirada(hoja.miradas, hoja.umbral_mirada_ms),
        *(
            Episodio(
                tipo=TipoEpisodio.SOMNOLENCIA,
                inicio_ms=tramo.inicio_ms,
                fin_ms=tramo.fin_ms,
                nivel=nivel,
            )
            for tramo, nivel in hoja.somnolencia
        ),
    ]
    try:
        return Anotacion(
            clip_id=hoja.clip_id,
            fps=hoja.fps,
            duracion_ms=hoja.duracion_ms,
            conduccion_ms=hoja.conduccion_ms,
            episodios=tuple(sorted(episodios, key=lambda e: (e.inicio_ms, e.tipo))),
            perclos=perclos_de_cierres(cierres, hoja.tramos_perclos, hoja.ventana_perclos_s),
            etiquetadores=(hoja.etiquetador,),
        )
    except ValidationError as error:
        # La anotación es un modelo; la hoja la escribe una persona. Un error de pydantic
        # con la ruta del campo no le dice a nadie qué línea del archivo arreglar.
        raise EtiquetadoInvalido(
            f"las marcas de `{hoja.clip_id}` no forman una anotación válida: {error}"
        ) from error


# ------------------------------------------------------------------- la hoja en disco

CABECERAS_OBLIGATORIAS = ("clip", "fps", "duracion_ms", "etiquetador")
CABECERAS = (
    *CABECERAS_OBLIGATORIAS,
    "umbral_cierre_ms",
    "umbral_mirada_ms",
    "ventana_perclos_s",
    "fuente_somnolencia",
)


def _entero(valor: str, campo: str, linea: int) -> int:
    try:
        return int(valor)
    except ValueError:
        raise EtiquetadoInvalido(f"línea {linea}: `{valor}` no es un entero en {campo}") from None


def _cabecera(lineas: list[tuple[int, str]]) -> dict[str, str]:
    cabecera: dict[str, str] = {}
    for numero, linea in lineas:
        clave, _, valor = linea.removeprefix("#").partition(":")
        clave, valor = clave.strip(), valor.strip()
        if clave not in CABECERAS:
            raise EtiquetadoInvalido(
                f"línea {numero}: `{clave}` no es una cabecera. Las que hay: {', '.join(CABECERAS)}"
            )
        if clave in cabecera:
            raise EtiquetadoInvalido(f"línea {numero}: `{clave}` está declarada dos veces")
        cabecera[clave] = valor
    faltan = [clave for clave in CABECERAS_OBLIGATORIAS if clave not in cabecera]
    if faltan:
        raise EtiquetadoInvalido(f"a la hoja le faltan cabeceras: {', '.join(faltan)}")
    return cabecera


def leer_hoja(texto: str) -> Hoja:
    """Lee la hoja de marcas. Los errores dicen la línea, porque los escribe una persona.

    El formato está en `docs/ETIQUETADO.md`: cabeceras `# clave: valor`, y después una
    marca por línea con `tipo`, `inicio_ms`, `fin_ms` y una nota opcional, separados por
    tabulaciones o por cualquier espacio en blanco.
    """
    cabeceras: list[tuple[int, str]] = []
    marcas: list[tuple[int, list[str]]] = []
    for numero, cruda in enumerate(texto.splitlines(), start=1):
        linea = cruda.strip()
        if not linea:
            continue
        if linea.startswith("#"):
            cabeceras.append((numero, linea))
            continue
        marcas.append((numero, linea.split()))

    cabecera = _cabecera(cabeceras)
    campos: dict[str, list[tuple[int, list[str]]]] = {tipo: [] for tipo in TIPOS_DE_MARCA}
    for numero, partes in marcas:
        if len(partes) < 3:
            raise EtiquetadoInvalido(
                f"línea {numero}: una marca es `tipo inicio_ms fin_ms [nota]`, y acá hay "
                f"{len(partes)} columna(s)"
            )
        tipo = partes[0]
        if tipo not in campos:
            raise EtiquetadoInvalido(
                f"línea {numero}: `{tipo}` no es una marca. Las que hay: "
                f"{', '.join(TIPOS_DE_MARCA)}"
            )
        campos[tipo].append((numero, partes))

    def _tramos(tipo: str) -> tuple[Tramo, ...]:
        return tuple(
            Tramo(
                inicio_ms=_entero(partes[1], tipo, numero),
                fin_ms=_entero(partes[2], tipo, numero),
            )
            for numero, partes in campos[tipo]
        )

    somnolencia = []
    for numero, partes in campos["somnolencia"]:
        if len(partes) < 4:
            raise EtiquetadoInvalido(
                f"línea {numero}: una marca de somnolencia lleva el nivel en la cuarta "
                f"columna ({', '.join(n for n in DrowsinessLevel)})"
            )
        try:
            nivel = DrowsinessLevel(partes[3])
        except ValueError:
            raise EtiquetadoInvalido(
                f"línea {numero}: `{partes[3]}` no es un nivel. Los que hay: "
                f"{', '.join(n for n in DrowsinessLevel)}"
            ) from None
        somnolencia.append(
            (
                Tramo(
                    inicio_ms=_entero(partes[1], "somnolencia", numero),
                    fin_ms=_entero(partes[2], "somnolencia", numero),
                ),
                nivel,
            )
        )

    return Hoja(
        clip_id=cabecera["clip"],
        fps=float(cabecera["fps"]),
        duracion_ms=int(cabecera["duracion_ms"]),
        etiquetador=cabecera["etiquetador"],
        umbral_cierre_ms=int(cabecera.get("umbral_cierre_ms", UMBRAL_CIERRE_MS)),
        umbral_mirada_ms=int(cabecera.get("umbral_mirada_ms", UMBRAL_MIRADA_MS)),
        ventana_perclos_s=int(cabecera.get("ventana_perclos_s", VENTANA_PERCLOS_S)),
        fuente_somnolencia=cabecera.get("fuente_somnolencia") or None,
        conduccion=_tramos("conduccion"),
        cierres=tuple(
            Cierre(
                inicio_ms=_entero(partes[1], "cierre", numero),
                fin_ms=_entero(partes[2], "cierre", numero),
            )
            for numero, partes in campos["cierre"]
        ),
        miradas=_tramos("mirada"),
        tramos_perclos=_tramos("perclos"),
        somnolencia=tuple(somnolencia),
    )


def cargar_hoja(ruta: Path) -> Hoja:
    return leer_hoja(ruta.read_text(encoding="utf-8"))
