"""Los dos relojes del equipo, y la licencia para que uno de ellos mienta.

El sobre del contrato lleva tres tiempos y el equipo produce dos: `uptime_ms`, monótono
desde el arranque, y `occurred_at`, la hora de pared. El tercero —`received_at`— lo pone el
servidor.

**La hora de pared va a estar mal y el simulador tiene que poder estarlo igual.** Un Android
en una cabina sin señal durante seis horas deriva; alguien le cambia la hora a mano para que
cuadre un reporte; el equipo arranca con el reloj en 1970 porque la batería del RTC se
descargó. Si el simulador sólo emite horas correctas, el servidor nunca se prueba contra el
único caso que con seguridad va a ocurrir.

Lo que **no** se puede desordenar es el monótono. `uptime_ms` no retrocede nunca, ni con el
reloj de pared saltando: es la única garantía de orden que tiene el sistema, y el arnés falla
a propósito si los dos relojes se contradicen.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta


class RelojInconsistente(Exception):
    """Se intentó hacer retroceder el tiempo monótono. Eso no es un modo hostil, es un bug."""


@dataclass
class Reloj:
    """El tiempo del equipo simulado. Avanza cuando se le dice, no con el reloj de la máquina.

    Que el tiempo sea explícito y no `datetime.now()` es lo que hace que una corrida del
    simulador sea reproducible: la misma secuencia de llamadas da los mismos sobres, y una
    prueba que falla se puede volver a correr.
    """

    arranque: datetime
    """Hora de pared **verdadera** del arranque. El equipo no la conoce; sirve de referencia."""

    desvio_ms: int = 0
    """Cuánto miente el reloj de pared ahora mismo. Positivo: el equipo se cree en el futuro."""

    deriva_ppm: float = 0.0
    """Cuánto se desvía por cada millón de ms transcurridos. Un cuarzo malo deriva ~50 ppm."""

    _uptime_ms: int = field(default=0, init=False)

    @property
    def uptime_ms(self) -> int:
        return self._uptime_ms

    def avanzar(self, ms: int) -> None:
        if ms < 0:
            raise RelojInconsistente(
                f"se intentó avanzar {ms} ms: el reloj monótono no retrocede, y es la única "
                "garantía de orden que tiene el sistema"
            )
        self._uptime_ms += ms

    @property
    def desvio_total_ms(self) -> int:
        """El desvío fijado más el que acumuló la deriva. Es lo que el servidor va a medir."""
        return self.desvio_ms + int(self._uptime_ms * self.deriva_ppm / 1_000_000)

    def ahora(self) -> datetime:
        """La hora de pared **como la cree el equipo**, desvío incluido."""
        return self.arranque + timedelta(milliseconds=self._uptime_ms + self.desvio_total_ms)

    def ahora_de_verdad(self) -> datetime:
        """La hora real del mismo instante. El equipo no tiene acceso a esto; el servidor sí."""
        return self.arranque + timedelta(milliseconds=self._uptime_ms)

    def desajustar(self, ms: int) -> None:
        """Mete un salto en la hora de pared sin tocar el monótono.

        Es el caso de alguien cambiando la hora a mano, o de un NTP que corrige de golpe
        después de medio turno sin señal. El salto puede ser hacia atrás: la hora de pared sí
        retrocede en la vida real, y el sistema tiene que aguantarlo.
        """
        self.desvio_ms += ms


def reloj_de(arranque: datetime | None = None, **extra: object) -> Reloj:
    """Un reloj con arranque fijo por omisión, para que las pruebas no dependan de hoy."""
    return Reloj(arranque=arranque or datetime(2026, 12, 3, 6, 0, 0, tzinfo=UTC), **extra)  # type: ignore[arg-type]
