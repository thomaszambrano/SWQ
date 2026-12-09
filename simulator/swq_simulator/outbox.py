"""El outbox del equipo: la cola local que hace que un evento no se pierda por no haber red.

Implementa el ADR 020. Lo que hay que saber antes de leer el código:

- Un equipo pasa turnos enteros sin señal, así que la cola se llena. Cuando se llena, el
  equipo **elige qué pierde**, y esa elección está ordenada por cuánto daño hace: primero lo
  que se reconstruye de otra fuente (latidos, odómetro), después lo que degrada el análisis
  sin falsear cifras (el ciclo de la alerta, los viajes), y de último lo irrenunciable (las
  detecciones, las transiciones de monitoreo que sostienen la cobertura del ADR 016, el turno
  que sostiene la atribución del ADR 014, y las fallas del equipo).
- Dentro de la misma clase se descarta lo más viejo: entre dos detecciones, la que está
  pasando ahora vale más que la de hace cuatro horas.
- **El descarte no es silencioso.** El outbox cuenta lo que tiró, y el equipo encola un
  `device_fault` con `fault=storage_full` al primer descarte.
- La entrega es *al menos una vez*: un lote se saca, se intenta enviar, y si falla **vuelve**.
  El servidor deduplica por `event_id` (UUIDv7), que es la llave de idempotencia. Un outbox
  que borra al sacar convierte cada corte de red en pérdida, y es el error que el proyecto
  anterior cometía al escribir directo a la base.

Lo que este módulo **no** hace: persistir. En el equipo real es SQLite en modo WAL; acá es
memoria, porque lo que se prueba es la política, no el almacenamiento.
"""

from collections import Counter
from collections.abc import Iterable, Iterator
from enum import IntEnum
from uuid import UUID

from swq_contracts import PAYLOADS, Event


class Clase(IntEnum):
    """Qué tan irrenunciable es un evento. El orden es el de descarte: menor se va primero."""

    DESCARTABLE = 0
    """El siguiente dice lo mismo: latido, muestra de odómetro."""

    NORMAL = 1
    """Perderlo degrada el análisis y no falsea ninguna cifra publicada."""

    IRRENUNCIABLE = 2
    """Sostiene una métrica, la atribución a una persona, o la salud del equipo."""


CLASE_POR_TIPO: dict[str, Clase] = {
    # Detección: es el producto.
    "prolonged_eye_closure": Clase.IRRENUNCIABLE,
    "perclos_high": Clase.IRRENUNCIABLE,
    "drowsiness_detected": Clase.IRRENUNCIABLE,
    "gaze_off_road": Clase.IRRENUNCIABLE,
    # Sin las transiciones, la cobertura del ADR 016 sale inflada: el servidor cree que el
    # monitoreo estuvo activo todo el tiempo que no le contaron lo contrario.
    "monitoring_state_changed": Clase.IRRENUNCIABLE,
    # Sin el turno no hay a quién atribuirle nada (ADR 014).
    "shift_start": Clase.IRRENUNCIABLE,
    "shift_end": Clase.IRRENUNCIABLE,
    # Es cómo el servidor se entera de que el equipo está en problemas, incluido este.
    "device_fault": Clase.IRRENUNCIABLE,
    # El ciclo de la alerta: qué hizo el conductor cuando le avisamos.
    "alert_raised": Clase.NORMAL,
    "alert_escalated": Clase.NORMAL,
    "alert_acknowledged": Clase.NORMAL,
    "alert_timeout": Clase.NORMAL,
    "alert_delivery_failed": Clase.NORMAL,
    "trip_start": Clase.NORMAL,
    "trip_end": Clase.NORMAL,
    # Telemetría: el siguiente la reemplaza. El odómetro es un contador acumulado, así que la
    # muestra que falta se reconstruye con la que sigue.
    "heartbeat": Clase.DESCARTABLE,
    "odometer_sample": Clase.DESCARTABLE,
}
"""La tabla del ADR 020. Explícita, en un solo lugar, con prueba de totalidad contra `PAYLOADS`.

Un tipo nuevo del contrato rompe `test_la_tabla_de_clases_cubre_todo_el_contrato` en vez de
caer en una clase por omisión, que es cómo un evento de fatiga terminaría siendo descartable
sin que nadie lo decidiera.
"""


def clase_de(evento: Event) -> Clase:
    return CLASE_POR_TIPO[evento.kind]


class Outbox:
    """Cola local acotada con la política de descarte del ADR 020.

    No es una `deque` con tope porque la política no es FIFO: el orden de salida es el de
    llegada, pero el orden de **descarte** es por clase. Las dos cosas a la vez necesitan
    saber qué clase tiene cada elemento, y eso es todo lo que esta clase agrega.
    """

    def __init__(self, capacidad: int = 10_000) -> None:
        if capacidad < 1:
            raise ValueError(f"capacidad={capacidad}: un outbox de cero no es una cola")
        self.capacidad = capacidad
        self._cola: list[Event] = []
        self._en_vuelo: dict[UUID, Event] = {}
        self.descartados: Counter[str] = Counter()
        """Cuántos se tiraron, por tipo. Es lo que viaja en el `device_fault`."""
        self.rechazados: Counter[str] = Counter()
        """Cuántos borró el equipo porque el servidor los rechazó de forma definitiva, por
        tipo. Separado de `descartados` a propósito: un descarte es una decisión del equipo
        cuando se le llenó la cola y viaja en el `device_fault`; un rechazo es una decisión
        del servidor y significa que el evento estaba mal. Sumarlos escondería cuál de los
        dos está pasando."""

    # ------------------------------------------------------------------ inspección

    def __len__(self) -> int:
        """Lo pendiente de verdad: la cola más lo que salió y todavía no fue confirmado."""
        return len(self._cola) + len(self._en_vuelo)

    def __iter__(self) -> Iterator[Event]:
        return iter(self._cola)

    @property
    def lleno(self) -> bool:
        return len(self) >= self.capacidad

    @property
    def total_descartado(self) -> int:
        return sum(self.descartados.values())

    @property
    def en_vuelo(self) -> int:
        return len(self._en_vuelo)

    # --------------------------------------------------------------------- escritura

    def encolar(self, evento: Event) -> list[Event]:
        """Mete un evento y devuelve lo que se perdió para que entrara.

        Lo que se pierde puede ser **el evento que llega**: pasa cuando todo lo que hay en la
        cola es estrictamente más irrenunciable que él, y es el caso del latido que no cabe
        entre detecciones. Descartarlo es la respuesta correcta —lo contrario sería tirar una
        detección para guardar un latido— y se cuenta igual que cualquier otro descarte.

        Devolver los descartados en vez de tragarlos es lo que permite que el equipo encole el
        `device_fault` del ADR 020: el outbox no puede hacerlo solo, porque armar un evento
        necesita el reloj y la secuencia, que son del equipo.
        """
        descartados: list[Event] = []
        while self.lleno:
            indice = self._victima(clase_de(evento))
            if indice is None:
                self.descartados[evento.kind] += 1
                return [*descartados, evento]
            victima = self._cola.pop(indice)
            self.descartados[victima.kind] += 1
            descartados.append(victima)
        self._cola.append(evento)
        return descartados

    def _victima(self, clase_entrante: Clase) -> int | None:
        """El más viejo de la clase más baja, mientras esa clase no valga más que la que entra.

        El empate cuenta: entre dos eventos igual de irrenunciables, el que está pasando ahora
        vale más que el de hace cuatro horas, que es lo que decidió el ADR 020. Rechazar lo
        nuevo descartaría justo el evento de fatiga que está ocurriendo, al revés de lo que el
        producto promete.
        """
        if not self._cola:
            return None
        # Se devuelve el índice y no el evento: `Event` compara por valor, así que dos latidos
        # idénticos son iguales entre sí y `list.remove` podría sacar el que no era.
        peor = min(range(len(self._cola)), key=lambda i: (clase_de(self._cola[i]), i))
        return peor if clase_de(self._cola[peor]) <= clase_entrante else None

    # ----------------------------------------------------------------------- envío

    def lote(self, tamano: int) -> tuple[Event, ...]:
        """Saca hasta `tamano` eventos en orden de llegada, sin borrarlos.

        Quedan *en vuelo* hasta que alguien confirme o devuelva. Un outbox que borra al sacar
        pierde el lote entero si el envío se corta a mitad, y entonces reintentar no sirve.
        """
        if tamano < 1:
            raise ValueError(f"tamaño de lote {tamano}: un lote vacío no es un envío")
        lote = tuple(self._cola[:tamano])
        del self._cola[:tamano]
        self._en_vuelo.update({evento.event_id: evento for evento in lote})
        return lote

    def confirmar(self, ids: Iterable[UUID]) -> int:
        """El servidor los aceptó: recién ahí se borran. Devuelve cuántos."""
        confirmados = 0
        for identificador in ids:
            if self._en_vuelo.pop(identificador, None) is not None:
                confirmados += 1
        return confirmados

    def rechazar(self, ids: Iterable[UUID]) -> int:
        """El servidor los rechazó de forma definitiva: se borran y se cuentan como pérdida.

        Se borran porque reintentarlos da el mismo resultado para siempre, y un evento que no
        va a entrar nunca ocupa el lugar de los que sí (ADR 028). Y se cuentan porque la
        diferencia entre «entregué 400 eventos» y «entregué 380 y perdí 20» es lo único que
        hace visible un bug de firmware antes de que alguien lo reporte.
        """
        rechazados = [
            evento
            for identificador in ids
            if (evento := self._en_vuelo.pop(identificador, None)) is not None
        ]
        self.rechazados.update(evento.kind for evento in rechazados)
        return len(rechazados)

    def devolver(self, ids: Iterable[UUID]) -> int:
        """El envío falló: vuelven al frente de la cola, en su orden original.

        Al frente y no al final: `seq` es monótona y un servidor que recibe 5, 6, 7 y después
        3 tiene que poder notar el hueco mientras existe, no al final del turno.
        """
        vueltos = [
            evento
            for identificador in ids
            if (evento := self._en_vuelo.pop(identificador, None)) is not None
        ]
        self._cola[:0] = sorted(vueltos, key=lambda e: e.seq)
        return len(vueltos)


def tipos_del_contrato() -> set[str]:
    """Los `kind` que el contrato define hoy. Para la prueba de totalidad de la tabla."""
    return {str(payload.model_fields["kind"].default) for payload in PAYLOADS}
