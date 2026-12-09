"""Los modos hostiles: la realidad que el laboratorio no tiene (ADR 012).

Un simulador amable no sirve para nada. Si la red siempre funciona, el reloj siempre está en
hora y el lote siempre llega entero, el servidor pasa todas las pruebas y falla el primer día
en un camión. Lo que acá se simula es, una por una, cada falla que ya se sabe que va a pasar:

- **La red se cae antes de entregar.** El lote vuelve a la cola y se reintenta.
- **La respuesta se corta después de entregar.** El servidor ya guardó y el equipo no se
  enteró: va a reenviar lo mismo. Es el caso que obliga a deduplicar por `event_id`, y el
  único que prueba de verdad que la entrega *al menos una vez* no duplica datos.
- **El servidor acepta parte del lote.** Confirma por id, no con un "ok", así que lo que el
  recibo no menciona vuelve. Un transporte que respondiera un booleano no podría expresar
  esto. Ojo con la diferencia: acá el servidor **calla** sobre la cola del lote, que es
  distinto de rechazarla —el rechazo es definitivo y lo borra (ADR 028)—. La red hostil no
  rechaza nada: una red no opina sobre si un evento es válido.
- **El lote llega desordenado.** `seq` existe justamente para que el orden de llegada no sea
  la historia: el servidor reordena, y si no lo hace, se nota acá.
- **Un tipo de evento que el servidor no conoce** (`como_tipo_desconocido`): un equipo con
  firmware más nuevo. La regla del contrato es guardarlo crudo, no descartarlo.

El reloj desviado no necesita nada de este módulo: es `reloj_de(desvio_ms=..., deriva_ppm=...)`
pasado al equipo, y desde ahí todos los sobres salen con la hora mal.

**Todo es determinista.** La aleatoriedad va por una `Random` con semilla fija, así que una
corrida que falla se puede volver a correr igual. Una prueba de red con `random` global es
una prueba que un día falla sola y nadie sabe por qué.
"""

import json
from dataclasses import dataclass
from random import Random

from swq_contracts import Event

from .transporte import EnvioFallido, Recibo, Transporte

SEMILLA = 20261203


@dataclass(frozen=True)
class Hostilidad:
    """Cuánto castiga la red. Cada campo es una probabilidad por envío, salvo el desorden."""

    perdida: float = 0.0
    """No llega: la señal se fue en el túnel. El servidor no recibe nada."""

    corte: float = 0.0
    """Llega y la respuesta se pierde. El servidor recibe; el equipo cree que falló."""

    parcial: float = 0.0
    """El servidor acepta un prefijo del lote y confirma sólo eso."""

    desorden: bool = False
    """El lote se entrega barajado. No es una probabilidad: o la red reordena o no."""


class RedHostil:
    """Un transporte que envuelve a otro y le mete la realidad en el medio.

    Es un `Transporte`, así que el equipo no se entera: esa es la prueba. Si el equipo
    necesitara saber que la red es mala para comportarse bien, no serviría de nada.
    """

    def __init__(
        self,
        destino: Transporte,
        hostilidad: Hostilidad = Hostilidad(),
        semilla: int = SEMILLA,
    ) -> None:
        self.destino = destino
        self.hostilidad = hostilidad
        self._azar = Random(semilla)
        self.intentos = 0
        self.perdidos = 0
        self.cortes = 0
        self.parciales = 0

    def enviar(self, lote: tuple[Event, ...]) -> Recibo:
        self.intentos += 1
        if self._ocurre(self.hostilidad.perdida):
            self.perdidos += 1
            raise EnvioFallido("la red se cayó antes de entregar el lote")

        entregado = lote
        if self.hostilidad.desorden and len(lote) > 1:
            barajado = list(lote)
            self._azar.shuffle(barajado)
            entregado = tuple(barajado)

        if self._ocurre(self.hostilidad.corte):
            self.destino.enviar(entregado)
            self.cortes += 1
            raise EnvioFallido("la respuesta se cortó después de que el servidor guardara")

        if len(entregado) > 1 and self._ocurre(self.hostilidad.parcial):
            cuantos = self._azar.randint(1, len(entregado) - 1)
            self.parciales += 1
            return self.destino.enviar(entregado[:cuantos])

        return self.destino.enviar(entregado)

    def _ocurre(self, probabilidad: float) -> bool:
        return probabilidad > 0.0 and self._azar.random() < probabilidad


def como_tipo_desconocido(evento: Event, kind: str = "driver_sneezed") -> str:
    """El mismo sobre, con un `kind` que este contrato no conoce. Devuelve el JSON crudo.

    Sirve para probar la regla que más caro sale equivocar: un equipo con firmware más nuevo
    manda un tipo que el servidor no entiende, y el servidor **lo guarda crudo** en vez de
    descartarlo. `parse` del contrato devuelve un `UnknownEvent` con esto.
    """
    crudo = evento.model_dump(mode="json")
    crudo["payload"]["kind"] = kind
    return json.dumps(crudo)
