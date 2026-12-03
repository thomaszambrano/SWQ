"""El equipo simulado tocando un clip anotado: la mitad del arnés que produce el stream.

Hasta acá el arnés sabía medir y no tenía con qué. Las métricas se probaban contra eventos
armados a mano en `conftest`, que es exactamente lo que no se puede embarcar: una fábrica de
eventos del banco no tiene outbox, no tiene secuencia, no entrega nada y no se parece a lo
que va a llegar en producción. El libreto cierra el lazo completo:

    anotación → equipo simulado → outbox → entrega → servidor → corrida → reporte

**Qué prueba esto que las métricas solas no probaban.** El arnés no puede verificarse a sí
mismo: si la tasa de detección sale 87,5%, nada dice si es la cifra correcta. Acá sí, porque
el stream se escribe al revés. La `Fidelidad` declara *por construcción* qué va a pasar —este
episodio no se detecta, este otro se detecta 400 ms tarde, acá hay una falsa alarma, acá la
cámara está tapada un minuto— y entonces el reporte tiene una respuesta conocida de antemano.
Una métrica que no coincide con el libreto es un bug del arnés, no una opinión.

**La dirección de la dependencia es a propósito** (ADR 021). El banco importa al equipo
simulado; el equipo simulado no sabe que existe un arnés, ni qué es una anotación, ni qué es
una tasa de detección. Al revés sería un equipo que conoce la métrica con la que lo miden.

**Nada de esto es un resultado de detección** (ADR 012). La `Corrida` sale con
`Procedencia.SIMULADOR` y el reporte abre diciéndolo. Lo que se mide acá es el arnés y el
camino del dato, no la calidad de un detector que todavía no existe.

Los fallos de etiquetado se niegan antes de tocar: una falsa alarma puesta dentro de un
episodio del mismo tipo *no es* una falsa alarma —el arnés la contaría como duplicado— y un
libreto que promete una cosa y produce otra deja de servir para verificar nada.
"""

from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Self

from pydantic import Field, model_validator

from swq_contracts import (
    ContributingSignal,
    DrowsinessDetected,
    Event,
    EventPayload,
    Eye,
    GazeDirection,
    GazeOffRoad,
    MonitoringQuality,
    MonitoringState,
    PerclosHigh,
    ProlongedEyeClosure,
)
from swq_simulator import Equipo, ServidorEnMemoria, reloj_de

from .corrida import Corrida, Procedencia
from .metricas import TOLERANCIA_MS
from .referencia import Anotacion, Episodio, Modelo, TipoEpisodio, VentanaPerclos

INICIO_POR_OMISION = datetime(2026, 12, 3, 12, 0, 0, tzinfo=UTC)
"""Hora de pared de t=0 del clip. Fija, para que una corrida no dependa del día."""

LATIDO_MS = 60_000
CONDUCTOR = "E-42"
VELOCIDAD_KMH = 60.0
CONFIANZA = 0.9
PERCLOS_DEL_EVENTO = 0.30
UMBRAL_PERCLOS = 0.15


class LibretoInvalido(Exception):
    """El libreto no puede producir lo que promete. El mensaje dice qué promesa y por qué."""


# ------------------------------------------------------------------- qué emite cada tipo


def _cierre(episodio: Episodio) -> EventPayload:
    return ProlongedEyeClosure(
        confidence=CONFIANZA,
        monitoring_quality=MonitoringQuality.GOOD,
        closure_ms=min(episodio.duracion_ms, 60_000),
        eye=Eye.BOTH,
    )


def _perclos_alto(episodio: Episodio) -> EventPayload:
    return PerclosHigh(
        confidence=CONFIANZA,
        monitoring_quality=MonitoringQuality.GOOD,
        perclos=PERCLOS_DEL_EVENTO,
        window_s=min(max(episodio.duracion_ms // 1_000, 10), 300),
        threshold=UMBRAL_PERCLOS,
    )


def _somnolencia(episodio: Episodio) -> EventPayload:
    if episodio.nivel is None:
        raise LibretoInvalido(
            f"episodio de somnolencia en {episodio.inicio_ms} ms sin nivel: el nivel es la "
            "afirmación del episodio y el evento no la puede inventar"
        )
    return DrowsinessDetected(
        confidence=CONFIANZA,
        monitoring_quality=MonitoringQuality.GOOD,
        level=episodio.nivel,
        contributing_signals=(ContributingSignal.PERCLOS, ContributingSignal.EYE_CLOSURE),
    )


def _mirada(episodio: Episodio) -> EventPayload:
    return GazeOffRoad(
        confidence=CONFIANZA,
        monitoring_quality=MonitoringQuality.GOOD,
        duration_ms=min(max(episodio.duracion_ms, 200), 60_000),
        direction=GazeDirection.RIGHT,
    )


PAYLOAD_POR_TIPO: dict[TipoEpisodio, Callable[[Episodio], EventPayload]] = {
    TipoEpisodio.CIERRE_PROLONGADO: _cierre,
    TipoEpisodio.PERCLOS_ALTO: _perclos_alto,
    TipoEpisodio.SOMNOLENCIA: _somnolencia,
    TipoEpisodio.MIRADA_FUERA_DE_VIA: _mirada,
}
"""Qué evento del contrato emite el equipo por cada tipo de episodio.

Tabla de totalidad, no `.get(tipo, algo)`: un tipo nuevo de episodio rompe una prueba en vez
de quedarse sin emitir nada y aparecer como un detector que falla. Los valores que no son el
tiempo son los mínimos legales: acá no se mide la calidad del payload, se mide el arnés.
"""

KIND_DE_FALSA_ALARMA = "prolonged_eye_closure"
"""Con qué tipo se emiten las falsas alarmas. Es el tipo contra el que se valida dónde caben."""


# ------------------------------------------------------------------------- la fidelidad


class Fidelidad(Modelo):
    """Qué tan bien *finge* detectar el equipo simulado. Es la respuesta conocida del reporte.

    Todo se declara por índice y por milisegundo, nunca por probabilidad: `pierde=(3,)` dice
    que el cuarto episodio no se detecta, y entonces la tasa es exactamente 7/8. Con una
    probabilidad habría que creerle al promedio, y una prueba que le cree al promedio no
    distingue un arnés correcto de uno que cuenta mal de vez en cuando.
    """

    latencia_ms: int = 0
    """Cuánto tarda el evento respecto al inicio del episodio. Negativo: el detector anticipa."""

    pierde: tuple[int, ...] = ()
    """Índices de episodios —en orden de inicio— que no se detectan."""

    duplica: tuple[int, ...] = ()
    """Índices que emiten un segundo evento dentro del episodio: histéresis, no falsa alarma."""

    falsas_alarmas_ms: tuple[int, ...] = ()
    """Offsets donde emitir una detección que ningún episodio respalda."""

    ciego: tuple[tuple[int, int], ...] = ()
    """Tramos `(inicio, fin)` donde el monitoreo no es confiable. Bajan la cobertura."""

    estado_ciego: MonitoringState = MonitoringState.CAMERA_BLOCKED
    """En qué estado entra durante un tramo ciego. `camera_blocked` es el caso que importa."""

    error_perclos: float = Field(default=0.0, ge=-1.0, le=1.0)
    """Cuánto se desvía el PERCLOS del detector del de referencia, ventana por ventana."""

    reporta_perclos: bool = True
    """Si el detector entrega ventanas de PERCLOS. En falso, el reporte avisa que no comparó."""

    @model_validator(mode="after")
    def _los_indices_no_se_repiten(self) -> Self:
        for nombre in ("pierde", "duplica"):
            indices: tuple[int, ...] = getattr(self, nombre)
            if len(set(indices)) != len(indices):
                raise ValueError(f"`{nombre}` repite un índice: {indices}")
            if any(indice < 0 for indice in indices):
                raise ValueError(f"`{nombre}` trae un índice negativo: {indices}")
        repetidos = sorted(set(self.pierde) & set(self.duplica))
        if repetidos:
            raise ValueError(
                f"los episodios {repetidos} están en `pierde` y en `duplica`: un episodio que "
                "no se detecta no puede además detectarse dos veces"
            )
        return self

    @model_validator(mode="after")
    def _los_tramos_ciegos_son_tramos(self) -> Self:
        anterior = -1
        for inicio, fin in self.ciego:
            if fin <= inicio:
                raise ValueError(f"tramo ciego de {inicio} a {fin} ms: no dura nada")
            if inicio < anterior:
                raise ValueError(
                    f"los tramos ciegos se solapan o están fuera de orden en {inicio} ms: "
                    "el equipo no puede estar dos veces en el mismo estado"
                )
            anterior = fin
        return self


# ---------------------------------------------------------------------------- el libreto

Accion = Callable[[Equipo], None]


def _abrir(conductor: str, equipo: Equipo) -> None:
    equipo.abrir_turno(conductor)
    equipo.arrancar_viaje(odometer_km=0.0)


def _cerrar(distancia_km: float, equipo: Equipo) -> None:
    equipo.terminar_viaje(distance_km=distancia_km)
    equipo.cerrar_turno()


def _cambiar(estado: MonitoringState, equipo: Equipo) -> None:
    equipo.cambiar_monitoreo(estado)


def _emitir(payload: EventPayload, equipo: Equipo) -> None:
    equipo.emitir(payload)


def _latir(equipo: Equipo) -> None:
    equipo.latir()


def _verificar(anotacion: Anotacion, fidelidad: Fidelidad, tolerancia_ms: int) -> None:
    """Rechaza el libreto que no puede producir lo que promete, antes de producir nada."""
    cuantos = len(anotacion.episodios)
    fuera = sorted({i for i in (*fidelidad.pierde, *fidelidad.duplica) if i >= cuantos})
    if fuera:
        raise LibretoInvalido(
            f"el libreto nombra los episodios {fuera} y la anotación tiene {cuantos}: "
            "un índice que no existe sería una promesa que el reporte no puede cumplir"
        )

    for _, fin in fidelidad.ciego:
        if fin > anotacion.duracion_ms:
            raise LibretoInvalido(
                f"tramo ciego hasta {fin} ms en un clip de {anotacion.duracion_ms} ms"
            )

    ventanas = [
        (episodio.inicio_ms - tolerancia_ms, episodio.fin_ms + tolerancia_ms)
        for episodio in anotacion.episodios
        if episodio.tipo is TipoEpisodio.CIERRE_PROLONGADO
    ]
    for offset in fidelidad.falsas_alarmas_ms:
        if not 0 <= offset <= anotacion.duracion_ms:
            raise LibretoInvalido(
                f"falsa alarma en {offset} ms, fuera del clip de {anotacion.duracion_ms} ms: "
                "el arnés la rechazaría como un reloj que no corresponde a este clip"
            )
        if any(desde <= offset <= hasta for desde, hasta in ventanas):
            raise LibretoInvalido(
                f"la falsa alarma de {offset} ms cae dentro de un episodio de "
                f"`{KIND_DE_FALSA_ALARMA}` (±{tolerancia_ms} ms de tolerancia): el arnés la "
                "contaría como duplicado, así que el libreto estaría prometiendo una falsa "
                "alarma que nunca va a aparecer en el reporte"
            )


def tocar(
    anotacion: Anotacion,
    equipo: Equipo,
    *,
    fidelidad: Fidelidad | None = None,
    latido_cada_ms: int = LATIDO_MS,
    tolerancia_ms: int = TOLERANCIA_MS,
    conductor: str = CONDUCTOR,
    velocidad_kmh: float = VELOCIDAD_KMH,
) -> None:
    """Hace que el equipo viva el clip, de t=0 al final, en orden de reloj.

    No entrega nada: eso es `equipo.drenar()`, y separarlo es lo que deja probar el clip que
    se grabó sin señal. El tiempo avanza acá y en ningún otro lado, así que dos corridas del
    mismo libreto producen la misma historia.
    """
    fidelidad = Fidelidad() if fidelidad is None else fidelidad
    if equipo.reloj.uptime_ms != 0:
        raise LibretoInvalido(
            f"el equipo ya lleva {equipo.reloj.uptime_ms} ms encendido: un clip se toca desde "
            "t=0, o los offsets del arnés no describen el clip"
        )
    _verificar(anotacion, fidelidad, tolerancia_ms)

    duracion = anotacion.duracion_ms
    distancia_km = round(velocidad_kmh * anotacion.denominador_ms / 3_600_000, 3)
    acciones: list[tuple[int, int, Accion]] = [(0, 0, partial(_abrir, conductor))]

    for inicio, fin in fidelidad.ciego:
        acciones.append((inicio, 1, partial(_cambiar, fidelidad.estado_ciego)))
        acciones.append((fin, 1, partial(_cambiar, MonitoringState.ACTIVE)))

    episodios = sorted(anotacion.episodios, key=lambda e: e.inicio_ms)
    for indice, episodio in enumerate(episodios):
        if indice in fidelidad.pierde:
            continue
        payload = PAYLOAD_POR_TIPO[episodio.tipo](episodio)
        offset = episodio.inicio_ms + fidelidad.latencia_ms
        if not 0 <= offset <= duracion:
            raise LibretoInvalido(
                f"con latencia de {fidelidad.latencia_ms} ms el episodio de "
                f"{episodio.inicio_ms} ms cae en {offset} ms, fuera del clip"
            )
        acciones.append((offset, 2, partial(_emitir, payload)))
        if indice in fidelidad.duplica:
            acciones.append((episodio.fin_ms, 2, partial(_emitir, payload)))

    falsa = PAYLOAD_POR_TIPO[TipoEpisodio.CIERRE_PROLONGADO]
    for offset in fidelidad.falsas_alarmas_ms:
        inventado = Episodio(
            tipo=TipoEpisodio.CIERRE_PROLONGADO, inicio_ms=offset, fin_ms=offset + 900
        )
        acciones.append((offset, 2, partial(_emitir, falsa(inventado))))

    if latido_cada_ms > 0:
        acciones += [(t, 3, _latir) for t in range(latido_cada_ms, duracion, latido_cada_ms)]

    acciones.append((duracion, 9, partial(_cerrar, distancia_km)))

    reloj = 0
    for offset, _, accion in sorted(acciones, key=lambda accion: (accion[0], accion[1])):
        equipo.avanzar(offset - reloj)
        reloj = offset
        accion(equipo)


def perclos_del_detector(anotacion: Anotacion, fidelidad: Fidelidad) -> tuple[VentanaPerclos, ...]:
    """Las ventanas de referencia corridas por el error declarado, sobre la misma rejilla.

    La rejilla tiene que ser la misma o `comparar_perclos` se niega, que es justo lo que ese
    control existe para hacer: dos series sobre ventanas distintas dan un número plausible.
    """
    if not fidelidad.reporta_perclos:
        return ()
    return tuple(
        VentanaPerclos(
            inicio_ms=ventana.inicio_ms,
            fin_ms=ventana.fin_ms,
            valor=min(1.0, max(0.0, round(ventana.valor + fidelidad.error_perclos, 6))),
        )
        for ventana in anotacion.perclos
    )


def reproducir(
    anotacion: Anotacion,
    *,
    fidelidad: Fidelidad | None = None,
    inicio_del_clip: datetime = INICIO_POR_OMISION,
    tolerancia_ms: int = TOLERANCIA_MS,
    latido_cada_ms: int = LATIDO_MS,
    conductor: str = CONDUCTOR,
    velocidad_kmh: float = VELOCIDAD_KMH,
) -> Corrida:
    """El camino completo: un equipo nuevo toca el clip, entrega todo, y sale la corrida.

    Los eventos de la corrida son los que **llegaron al servidor**, no los que el equipo quiso
    mandar. Con la red limpia son los mismos; cuando no lo son, la diferencia es el hueco en
    `seq`, y el arnés se niega a medir un stream con huecos.
    """
    fidelidad = Fidelidad() if fidelidad is None else fidelidad
    servidor = ServidorEnMemoria()
    equipo = Equipo(servidor, reloj=reloj_de(inicio_del_clip))
    tocar(
        anotacion,
        equipo,
        fidelidad=fidelidad,
        latido_cada_ms=latido_cada_ms,
        tolerancia_ms=tolerancia_ms,
        conductor=conductor,
        velocidad_kmh=velocidad_kmh,
    )
    equipo.drenar()
    return corrida_de(
        anotacion,
        servidor.eventos,
        inicio_del_clip=inicio_del_clip,
        fidelidad=fidelidad,
        detector_version=equipo.detector_version,
        thresholds_version=equipo.thresholds_version,
        tolerancia_ms=tolerancia_ms,
    )


def corrida_de(
    anotacion: Anotacion,
    eventos: tuple[Event, ...],
    *,
    inicio_del_clip: datetime,
    fidelidad: Fidelidad | None = None,
    detector_version: str,
    thresholds_version: str,
    tolerancia_ms: int = TOLERANCIA_MS,
) -> Corrida:
    """Arma la corrida con lo que llegó. Sirve para medir un stream entregado por otro camino."""
    return Corrida(
        anotacion=anotacion,
        eventos=eventos,
        inicio_del_clip=inicio_del_clip,
        procedencia=Procedencia.SIMULADOR,
        detector_version=detector_version,
        thresholds_version=thresholds_version,
        perclos_detector=perclos_del_detector(
            anotacion, Fidelidad() if fidelidad is None else fidelidad
        ),
        tolerancia_ms=tolerancia_ms,
    )
