"""Las métricas del arnés, como funciones sobre datos y nada más.

Son funciones puras sobre una anotación y una lista de eventos: no abren video, no cargan
pesos y no necesitan una cámara. Por eso se pueden probar en CI hoy, y por eso se
construyen antes que el detector (ADR 008).

**La regla de emparejamiento es la métrica.** Casi todo el poder de hacer que un detector
se vea bien está acá, no en el detector: si dos eventos dentro de un mismo episodio cuentan
como dos aciertos, la tasa de detección sube sola; si cuentan como un acierto y una falsa
alarma, baja sola. Así que el emparejamiento es explícito, es uno a uno, y separa tres
cosas que normalmente se mezclan en una:

- **verdadero**: el primer evento del tipo correcto que cae dentro del episodio (± tolerancia),
- **duplicado**: otro evento del mismo tipo dentro de un episodio ya emparejado — no es un
  acierto más, pero tampoco es una falsa alarma: es ruido de histéresis,
- **falso**: un evento que no cae en ningún episodio de su tipo.

La latencia conserva el signo. Un evento que llega 400 ms *antes* del inicio etiquetado da
-400 ms, y eso se reporta tal cual: puede significar que el detector anticipa, o que el
etiquetado está corrido, y aplanarlo a cero esconde las dos.
"""

from collections import defaultdict
from datetime import datetime
from math import ceil
from typing import Self
from uuid import UUID

from pydantic import Field, model_validator

from swq_contracts import Event, MonitoringState, MonitoringStateChanged

from .referencia import KIND_ESPERADO, Anotacion, Episodio, Modelo, VentanaPerclos

TOLERANCIA_MS = 1_500
"""Cuánto puede desviarse un evento del tramo etiquetado y seguir siendo el mismo hecho.

Un segundo y medio es generoso a propósito: el etiquetado humano del instante exacto en que
un párpado quedó cerrado tiene ese orden de error. Es un parámetro de la corrida y viaja en
el reporte, porque una tasa de detección sin su tolerancia no se puede comparar con otra.
"""

DESFASE_TOLERADO_MS = 250
"""Cuánto puede diferir `previous_state_duration_ms` de lo que dicen los tiempos."""

ESTADOS_CONFIABLES: frozenset[MonitoringState] = frozenset({MonitoringState.ACTIVE})
"""Sólo `active` cuenta como tiempo monitoreado.

`low_confidence` no: es justo el estado donde el detector no sabe, y contarlo como cobertura
es cómo una flota con la cámara sucia termina mostrando mejores números que una limpia.
"""

ESTADOS_LAXOS: frozenset[MonitoringState] = ESTADOS_CONFIABLES | frozenset(
    {MonitoringState.LOW_CONFIDENCE, MonitoringState.LOW_LIGHT}
)
"""El criterio permisivo, que se reporta **al lado** del estricto y nunca en su lugar.

Elegir `active` y nada más es lo correcto, pero tiene un costo que no se ve en el número: de
noche, o con gafas, el equipo va a pasar mucho tiempo en `low_confidence` y `low_light`, y
una cobertura estricta del 40% no distingue entre "la cámara estaba tapada" y "era de noche
y el detector dudaba". Las dos fracciones juntas sí lo distinguen: si la estricta es baja y
la laxa alta, el clip es difícil; si las dos son bajas, el monitoreo no estaba funcionando.

Las tasas se siguen dividiendo por el tiempo **estricto**. Esto es para leer, no para dividir.
"""

ESTADOS_SIN_ROSTRO: frozenset[MonitoringState] = frozenset(
    {MonitoringState.NO_FACE, MonitoringState.FACE_PARTIAL}
)


class Deteccion(Modelo):
    """Un evento reducido a lo que la métrica necesita: qué fue y cuándo, desde t=0 del clip."""

    event_id: UUID
    kind: str
    offset_ms: int


class EpisodioDetectado(Modelo):
    episodio: Episodio
    event_id: UUID
    latencia_ms: int
    """Con signo: negativo si el evento llegó antes del inicio etiquetado."""


class Emparejamiento(Modelo):
    detectados: tuple[EpisodioDetectado, ...]
    perdidos: tuple[Episodio, ...]
    duplicados: tuple[Deteccion, ...]
    falsos: tuple[Deteccion, ...]


class Latencias(Modelo):
    """Resumen de latencias. Los percentiles son de rango más cercano, sin interpolar.

    Interpolar con cinco episodios inventa valores que ningún episodio tuvo. Con pocos datos
    es mejor un número real que uno suave.
    """

    detectados: int = Field(ge=0)
    perdidos: int = Field(ge=0)
    min_ms: int | None = None
    p50_ms: int | None = None
    p95_ms: int | None = None
    max_ms: int | None = None

    @property
    def episodios(self) -> int:
        return self.detectados + self.perdidos

    @property
    def tasa_de_deteccion(self) -> float | None:
        """`None` cuando el clip no tiene episodios: 0/0 no es 0% de detección."""
        return None if self.episodios == 0 else self.detectados / self.episodios

    @model_validator(mode="after")
    def _los_percentiles_existen_si_hubo_deteccion(self) -> Self:
        hay = self.detectados > 0
        for nombre in ("min_ms", "p50_ms", "p95_ms", "max_ms"):
            if hay != (getattr(self, nombre) is not None):
                raise ValueError(
                    f"{nombre}={getattr(self, nombre)} con detectados={self.detectados}: "
                    "los percentiles van si y sólo si hubo algo que medir"
                )
        return self


class ComparacionPerclos(Modelo):
    """El PERCLOS del detector contra el de referencia, ventana por ventana."""

    ventanas: int = Field(ge=1)
    mae: float = Field(ge=0.0)
    sesgo: float
    """Media con signo de (detector - referencia). Positivo: el detector sobreestima."""
    max_error: float = Field(ge=0.0)


class Cobertura(Modelo):
    """Cuánto tiempo del clip el monitoreo estuvo en cada estado."""

    duracion_ms: int = Field(gt=0)
    ms_por_estado: dict[MonitoringState, int]

    @property
    def ms_confiables(self) -> int:
        return sum(ms for estado, ms in self.ms_por_estado.items() if estado in ESTADOS_CONFIABLES)

    @property
    def ms_laxos(self) -> int:
        """Confiables más los estados donde el detector seguía viendo, pero dudaba."""
        return sum(ms for estado, ms in self.ms_por_estado.items() if estado in ESTADOS_LAXOS)

    @property
    def fraccion(self) -> float:
        return self.ms_confiables / self.duracion_ms

    @property
    def fraccion_laxa(self) -> float:
        return self.ms_laxos / self.duracion_ms

    @model_validator(mode="after")
    def _el_tiempo_cuadra(self) -> Self:
        total = sum(self.ms_por_estado.values())
        if total != self.duracion_ms:
            raise ValueError(
                f"los estados suman {total} ms y el clip dura {self.duracion_ms} ms: "
                "falta o sobra tiempo, y la cobertura sería una fracción inventada"
            )
        return self


# --------------------------------------------------------------------------- extracción


def offset_ms(evento: Event, inicio_del_clip: datetime) -> int:
    """Milisegundos desde el inicio del clip, según el reloj de pared del equipo."""
    return round((evento.occurred_at - inicio_del_clip).total_seconds() * 1000)


def detecciones(
    eventos: tuple[Event, ...], inicio_del_clip: datetime, duracion_ms: int
) -> tuple[Deteccion, ...]:
    """Pasa los eventos de detección a offsets, y rechaza lo que no cabe en el clip.

    Un evento fuera de `[0, duracion_ms]` en una reproducción de clip no es un dato raro: es
    un reloj que no corresponde a este clip. Devolver métricas sobre eso es peor que fallar.
    """
    kinds = set(KIND_ESPERADO.values())
    salida: list[Deteccion] = []
    for evento in eventos:
        if evento.kind not in kinds:
            continue
        offset = offset_ms(evento, inicio_del_clip)
        if not 0 <= offset <= duracion_ms:
            raise ValueError(
                f"el evento {evento.event_id} ({evento.kind}) cae en {offset} ms, fuera del "
                f"clip de {duracion_ms} ms: el reloj del equipo no corresponde a este clip"
            )
        salida.append(Deteccion(event_id=evento.event_id, kind=evento.kind, offset_ms=offset))
    return tuple(sorted(salida, key=lambda d: (d.offset_ms, str(d.event_id))))


def transiciones(
    eventos: tuple[Event, ...], inicio_del_clip: datetime
) -> tuple[tuple[int, MonitoringStateChanged], ...]:
    pares = [
        (offset_ms(evento, inicio_del_clip), evento.payload)
        for evento in eventos
        if isinstance(evento.payload, MonitoringStateChanged)
    ]
    return tuple(sorted(pares, key=lambda par: par[0]))


# ---------------------------------------------------------------------------- métricas


def emparejar(
    anotacion: Anotacion,
    vistas: tuple[Deteccion, ...],
    tolerancia_ms: int = TOLERANCIA_MS,
) -> Emparejamiento:
    """Uno a uno, el más temprano primero. Ver el encabezado del módulo."""
    por_kind: dict[str, list[Deteccion]] = defaultdict(list)
    for vista in vistas:
        por_kind[vista.kind].append(vista)

    consumidos: set[UUID] = set()
    detectados: list[EpisodioDetectado] = []
    perdidos: list[Episodio] = []

    for episodio in sorted(anotacion.episodios, key=lambda e: e.inicio_ms):
        kind = KIND_ESPERADO[episodio.tipo]
        desde, hasta = episodio.inicio_ms - tolerancia_ms, episodio.fin_ms + tolerancia_ms
        elegida = next(
            (
                vista
                for vista in por_kind[kind]
                if vista.event_id not in consumidos and desde <= vista.offset_ms <= hasta
            ),
            None,
        )
        if elegida is None:
            perdidos.append(episodio)
            continue
        consumidos.add(elegida.event_id)
        detectados.append(
            EpisodioDetectado(
                episodio=episodio,
                event_id=elegida.event_id,
                latencia_ms=elegida.offset_ms - episodio.inicio_ms,
            )
        )

    duplicados: list[Deteccion] = []
    falsos: list[Deteccion] = []
    for vista in vistas:
        if vista.event_id in consumidos:
            continue
        dentro = any(
            KIND_ESPERADO[episodio.tipo] == vista.kind
            and episodio.inicio_ms - tolerancia_ms
            <= vista.offset_ms
            <= episodio.fin_ms + tolerancia_ms
            for episodio in anotacion.episodios
        )
        (duplicados if dentro else falsos).append(vista)

    return Emparejamiento(
        detectados=tuple(detectados),
        perdidos=tuple(perdidos),
        duplicados=tuple(duplicados),
        falsos=tuple(falsos),
    )


def percentil(valores: list[int], p: float) -> int:
    """Rango más cercano, sin interpolación. `p` en (0, 1]."""
    ordenados = sorted(valores)
    indice = max(1, ceil(p * len(ordenados))) - 1
    return ordenados[indice]


def latencias(emparejamiento: Emparejamiento) -> Latencias:
    medidas = [d.latencia_ms for d in emparejamiento.detectados]
    if not medidas:
        return Latencias(detectados=0, perdidos=len(emparejamiento.perdidos))
    return Latencias(
        detectados=len(medidas),
        perdidos=len(emparejamiento.perdidos),
        min_ms=min(medidas),
        p50_ms=percentil(medidas, 0.5),
        p95_ms=percentil(medidas, 0.95),
        max_ms=max(medidas),
    )


def comparar_perclos(
    referencia: tuple[VentanaPerclos, ...], detector: tuple[VentanaPerclos, ...]
) -> ComparacionPerclos:
    """Compara dos series sobre la **misma** rejilla de ventanas, o falla.

    Comparar ventanas desalineadas da un número plausible y falso, que es el peor tipo de
    número. Si el detector usa otra ventana que la referencia, eso se arregla en el detector.
    """
    rejilla_ref = [(v.inicio_ms, v.fin_ms) for v in referencia]
    rejilla_det = [(v.inicio_ms, v.fin_ms) for v in detector]
    if not rejilla_ref:
        raise ValueError("no hay PERCLOS de referencia: no hay nada contra qué comparar")
    if rejilla_ref != rejilla_det:
        raise ValueError(
            f"las rejillas de PERCLOS no coinciden: la referencia tiene {len(rejilla_ref)} "
            f"ventanas y el detector {len(rejilla_det)}, o están en otras posiciones. "
            "Comparar ventanas distintas da un número que parece válido y no lo es"
        )
    errores = [d.valor - r.valor for r, d in zip(referencia, detector, strict=True)]
    return ComparacionPerclos(
        ventanas=len(errores),
        mae=sum(abs(e) for e in errores) / len(errores),
        sesgo=sum(errores) / len(errores),
        max_error=max(abs(e) for e in errores),
    )


def reconstruir_cobertura(
    cambios: tuple[tuple[int, MonitoringStateChanged], ...],
    estado_inicial: MonitoringState,
    duracion_ms: int,
    desfase_tolerado_ms: int = DESFASE_TOLERADO_MS,
) -> Cobertura:
    """Reconstruye el tiempo por estado desde las transiciones. Es el ADR 013 en acción.

    El tipo único `monitoring_state_changed` se eligió, entre otras cosas, para poder
    reconstruir esto. Acá se cobra: dos verificaciones que un estado suelto por evento no
    permitiría hacer.

    1. `from_state` tiene que coincidir con el estado en que veníamos. Si no, el equipo perdió
       una transición o su máquina de estados está mal, y la cobertura calculada sería falsa.
    2. `previous_state_duration_ms` tiene que coincidir con lo que dicen los offsets. Son dos
       números del mismo equipo sobre el mismo hecho; que no cuadren es un bug suyo. La primera
       transición se exceptúa: su estado previo empezó antes del clip.
    """
    ms_por_estado: dict[MonitoringState, int] = defaultdict(int)
    estado, desde = estado_inicial, 0

    for indice, (offset, cambio) in enumerate(cambios):
        if offset > duracion_ms:
            raise ValueError(f"transición en {offset} ms, fuera del clip de {duracion_ms} ms")
        if cambio.from_state is not estado:
            raise ValueError(
                f"la transición de {offset} ms viene de {cambio.from_state} pero el estado "
                f"era {estado}: falta una transición, y sin ella la cobertura es inventada"
            )
        duracion = offset - desde
        if indice > 0 and abs(cambio.previous_state_duration_ms - duracion) > desfase_tolerado_ms:
            raise ValueError(
                f"la transición de {offset} ms declara {cambio.previous_state_duration_ms} ms "
                f"en {cambio.from_state}, y entre eventos pasaron {duracion} ms: el equipo se "
                "contradice consigo mismo"
            )
        ms_por_estado[estado] += duracion
        estado, desde = cambio.to_state, offset

    ms_por_estado[estado] += duracion_ms - desde
    return Cobertura(duracion_ms=duracion_ms, ms_por_estado=dict(ms_por_estado))


def perdidas_de_rostro(cambios: tuple[tuple[int, MonitoringStateChanged], ...]) -> int:
    return sum(1 for _, cambio in cambios if cambio.to_state in ESTADOS_SIN_ROSTRO)


def por_hora(cantidad: int, ms: int) -> float | None:
    """Tasa por hora, o `None` si el denominador es cero.

    Devolver 0,0 cuando no hubo tiempo medible es la mentira más cómoda del arnés: una
    corrida sin cobertura mostraría cero falsas alarmas por hora.
    """
    return None if ms <= 0 else cantidad * 3_600_000 / ms
