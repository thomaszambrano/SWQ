"""Cómo el equipo entrega, y qué ve el otro lado cuando entrega mal.

Dos piezas y una regla.

El **transporte** es un protocolo con un solo método: recibe un lote y devuelve un recibo
con los `event_id` que el servidor aceptó y los que rechazó de forma definitiva. Lo que no
aparece en ninguna de las dos listas, el equipo lo reencola. Que la confirmación sea por id
y no un simple "ok" es lo que permite un lote parcialmente aceptado sin perder ni duplicar:
el servidor dice exactamente qué guardó.

El rechazo va aparte y no mezclado con lo aceptado (ADR 028). Un evento que un bug de
firmware dejó inválido no va a entrar nunca, así que el equipo lo borra —si lo reencolara,
llenaría la cola y empezaría a descartar eventos buenos— pero lo cuenta como pérdida, que
es distinto de haberlo entregado.

El **servidor en memoria** es el otro lado, con la única lógica que importa para probar al
equipo: deduplicar por `event_id`. No es la plataforma —esa se construye en la fase 2— pero
sí implementa la promesa que hace idempotente a la entrega *al menos una vez*, y lleva la
cuenta de cuántos sobres repetidos le llegaron, que es la medida de cuánto cuesta reintentar.

La regla: **el servidor nunca mira `device_id` para autenticar.** El campo viaja para poder
auditar un equipo que afirma ser otro, y acá se usa sólo para agrupar. Lo dice el contrato.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Protocol
from uuid import UUID

from swq_contracts import DeviceFault, Event


class EnvioFallido(Exception):
    """No se pudo entregar: no hay red, el servidor devolvió error, o la respuesta se cortó.

    El equipo no distingue los tres casos, y eso es correcto: en todos reencola y reintenta.
    La diferencia la ve el servidor, que en el tercero ya guardó el lote y va a recibirlo de
    nuevo — por eso deduplica.
    """


class EquipoRevocado(Exception):
    """El servidor dice que este equipo ya no es de la flota.

    **No hereda de `EnvioFallido` a propósito.** Un envío fallido se reintenta; esto no se
    reintenta nunca. Un equipo revocado que insiste es un aparato robado golpeando la puerta,
    y el único comportamiento correcto es dejar de hablar (ADR 005, ADR 027).
    """


@dataclass(frozen=True, slots=True)
class Rechazo:
    """Un evento que el servidor no va a aceptar nunca, con la razón."""

    event_id: UUID | None
    tipo: str
    """El `type` estable del ADR 026, sin el prefijo: `evento-invalido`, `seq-repetida`."""
    detalle: str


@dataclass(frozen=True, slots=True)
class Recibo:
    """Qué pasó con cada evento del lote. Lo que no está en ninguna lista, se reencola."""

    aceptados: tuple[UUID, ...] = ()
    rechazados: tuple[Rechazo, ...] = field(default=())

    @property
    def ids_rechazados(self) -> tuple[UUID, ...]:
        return tuple(r.event_id for r in self.rechazados if r.event_id is not None)


class Transporte(Protocol):
    """Lo mínimo que el equipo necesita para entregar."""

    def enviar(self, lote: tuple[Event, ...]) -> Recibo:
        """Entrega el lote y devuelve su recibo, o levanta `EnvioFallido`."""
        ...


class ServidorEnMemoria:
    """El otro lado: acepta todo, deduplica por `event_id` y se deja interrogar.

    Lo que se le pregunta en las pruebas no es "¿llegó?" sino las dos cosas que el ADR 020
    hizo observables: **qué huecos de `seq` quedaron** y **cuáles están explicados** por un
    `device_fault` con `fault=storage_full`. Un hueco explicado es un descarte declarado; uno
    sin explicación es pérdida de verdad, y se investiga distinto.
    """

    def __init__(self) -> None:
        self.aceptados: dict[UUID, Event] = {}
        self.entregas = 0
        """Sobres recibidos, contando repetidos. Es el costo de reintentar."""
        self.duplicados = 0

    def enviar(self, lote: tuple[Event, ...]) -> Recibo:
        for evento in lote:
            self.entregas += 1
            if evento.event_id in self.aceptados:
                self.duplicados += 1
            else:
                self.aceptados[evento.event_id] = evento
        return Recibo(aceptados=tuple(evento.event_id for evento in lote))

    # ------------------------------------------------------------------- interrogatorio

    def __len__(self) -> int:
        return len(self.aceptados)

    @property
    def eventos(self) -> tuple[Event, ...]:
        """Lo guardado, en el orden que el equipo le dio, no en el que llegó.

        Reordenar por `seq` es lo que hace el servidor para reconstruir la secuencia: que los
        lotes lleguen desordenados no puede cambiar la historia que se reconstruye.
        """
        return tuple(
            sorted(self.aceptados.values(), key=lambda evento: (evento.device_id, evento.seq))
        )

    def de_tipo(self, kind: str) -> tuple[Event, ...]:
        return tuple(evento for evento in self.eventos if evento.kind == kind)

    def huecos(self) -> dict[str, tuple[tuple[int, int], ...]]:
        """Los tramos de `seq` que faltan, por equipo. Un hueco es evidencia de pérdida."""
        secuencias: defaultdict[str, list[int]] = defaultdict(list)
        for evento in self.aceptados.values():
            secuencias[evento.device_id].append(evento.seq)
        huecos: dict[str, tuple[tuple[int, int], ...]] = {}
        for device_id, seqs in secuencias.items():
            ordenadas = sorted(seqs)
            faltantes = tuple(
                (anterior + 1, siguiente - 1)
                for anterior, siguiente in pairwise(ordenadas)
                if siguiente - anterior > 1
            )
            if faltantes:
                huecos[device_id] = faltantes
        return huecos

    def descartes_declarados(self) -> tuple[Event, ...]:
        """Los `device_fault` que dicen que el equipo se quedó sin espacio."""
        return tuple(
            evento
            for evento in self.de_tipo("device_fault")
            if getattr(evento.payload, "fault", None) is DeviceFault.STORAGE_FULL
        )
