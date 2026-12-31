"""El lazo del outbox: reclamar una fila, hacer su efecto, marcarla. En ese orden y en una
sola transacción (ADR 029).

No hay Redis, ni Celery, ni ARQ. La tabla `outbox` ya es una cola, y es transaccional: la
ingesta la escribe en la misma transacción que aceptó el evento, así que no hay ventana entre
«el evento entró» y «el aviso existe». Poner una cola encima obligaría a alguien a mover
filas de la base a la cola, y ese alguien puede morir entre el `commit` y el `push` —el
mismo modo de falla que el outbox existe para cerrar, un nivel más arriba y con dos lugares
donde buscarlo—.

Las cuatro decisiones del lazo, con lo que pasa si no están:

1. **`for update skip locked`, una fila a la vez.** Sin `skip locked`, dos réplicas del
   worker se bloquean mutuamente en la fila más vieja; con él, cada una toma la siguiente
   libre. Eso no es escalabilidad —una sobra al volumen real— sino despliegue: durante un
   despliegue rodante hay dos procesos vivos un rato.
2. **El efecto y la marca, en la misma transacción.** Un worker que muere en el medio no
   deja un caso sin marcar ni una marca sin caso.
3. **El manejador adentro de un `savepoint`.** Si levanta, se deshace su trabajo, sube
   `attempts` y la fila **se queda pendiente**. Un aviso que no se procesó no puede verse
   igual que uno que sí.
4. **Un cursor `id > :desde` dentro de la pasada.** Sin él, la fila que acaba de fallar es la
   siguiente que se elige, y el worker gira sobre ella sin avanzar.

El orden es por `id` y no por `created_at`: dos filas de la misma transacción comparten el
`created_at` al microsegundo y el orden quedaría indefinido.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import text

from ..db.enums import TemaDeOutbox
from .barrido import barrer
from .casos import agrupar
from .huecos import revisar_hueco

if TYPE_CHECKING:  # pragma: no cover
    from collections.abc import Callable

    from sqlalchemy import Connection, Engine

    from .reglas import ReglaDelWorker

log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Aviso:
    """Una fila del outbox, ya reclamada."""

    id: int
    topic: str
    event_id: UUID | None
    device_id: str | None
    payload: dict[str, Any]
    attempts: int


@dataclass(slots=True)
class Tanda:
    """Lo que hizo una pasada. Se registra y, en pruebas, se afirma contra ella."""

    procesados: int = 0
    fallidos: int = 0
    efectos: Counter[str] = field(default_factory=Counter)

    @property
    def vacia(self) -> bool:
        return self.procesados == 0 and self.fallidos == 0


class TemaSinManejador(Exception):
    """Un tema del outbox que nadie atiende.

    Hoy no hay ninguno: el vocabulario tiene dos temas y los dos tienen manejador desde el
    ADR 031, que sacó `device_silent` y `case_sla_due` de la lista en vez de dejarlos
    esperando uno. Esto es la red para el día que alguien agregue un tema a la restricción
    antes de escribir su manejador.

    Es un fallo y no un éxito a propósito. Marcar la fila publicada la borraría de la cola
    sin que nadie la haya atendido; dejarla pendiente la deja contada en `attempts` y
    visible en la tabla, y el día que se escriba el manejador, lo acumulado se procesa.
    """


def una_pasada(motor: Engine, regla: ReglaDelWorker) -> Tanda:
    """Hasta `filas_por_pasada` avisos pendientes, cada uno en su transacción."""
    tanda = Tanda()
    desde = 0
    for _ in range(regla.filas_por_pasada):
        resultado = _una_fila(motor, regla, desde)
        if resultado is None:
            break
        desde, efecto = resultado
        if efecto is None:
            tanda.fallidos += 1
        else:
            tanda.procesados += 1
            tanda.efectos[efecto] += 1
    return tanda


def correr(
    motor: Engine,
    regla: ReglaDelWorker,
    *,
    parar: Callable[[], bool],
    dormir: Callable[[float], None] = time.sleep,
    reloj: Callable[[], float] = time.monotonic,
) -> None:
    """Pasadas hasta que `parar()` diga que sí, con el barrido en su propio intervalo.

    Duerme sólo si la pasada quedó vacía. Si procesó algo hay cola, y dormir con cola es
    latencia regalada: un caso crítico esperando cinco segundos porque el worker decidió
    descansar entre dos filas.

    El barrido va acá y no en una pasada aparte porque no es una fila: es el reloj (ADR 031).
    Corre al arrancar y después cada `barrido.intervalo_s`, medido con `monotonic` y no con
    la hora de pared, que puede saltar hacia atrás con un ajuste de NTP y dejar el barrido
    dormido.

    `parar`, `dormir` y `reloj` entran por parámetro porque son lo que una prueba tiene que
    poder sustituir: con ellos adentro, probar el lazo exigiría señales y relojes de verdad.
    """
    proximo_barrido = reloj()
    while not parar():
        if reloj() >= proximo_barrido:
            barrer(motor, regla)
            proximo_barrido = reloj() + regla.barrido.intervalo_s
        tanda = una_pasada(motor, regla)
        if tanda.vacia:
            dormir(regla.intervalo_s)
            continue
        log.info(
            "pasada del worker",
            extra={
                "procesados": tanda.procesados,
                "fallidos": tanda.fallidos,
                **tanda.efectos,
            },
        )


def _una_fila(motor: Engine, regla: ReglaDelWorker, desde: int) -> tuple[int, str | None] | None:
    """Una fila: reclamar, manejar, marcar. `None` si no quedaba ninguna pendiente.

    Devuelve el `id` de la fila —para que la pasada avance el cursor— y el efecto, o `None`
    como efecto si el manejador falló.
    """
    with motor.begin() as conexion:
        aviso = _reclamar(conexion, desde)
        if aviso is None:
            return None
        try:
            # El `savepoint` es lo que permite deshacer el trabajo del manejador y escribir
            # igual el contador de intentos en la misma transacción. Sin él, el `rollback`
            # se llevaría también la cuenta, y una fila que falla mil veces se vería como
            # una que nunca se intentó.
            with conexion.begin_nested():
                efecto = _manejar(conexion, aviso, regla)
        except Exception:
            log.exception(
                "el aviso no se pudo procesar",
                extra={"outbox_id": aviso.id, "topic": aviso.topic, "attempts": aviso.attempts},
            )
            _contar_intento(conexion, aviso.id, publicado=False)
            return aviso.id, None
        _contar_intento(conexion, aviso.id, publicado=True)
        return aviso.id, efecto


def _reclamar(conexion: Connection, desde: int) -> Aviso | None:
    fila = conexion.execute(
        text(
            "select id, topic, event_id, device_id, payload, attempts from outbox "
            "where published_at is null and id > :desde order by id limit 1 "
            "for update skip locked"
        ),
        {"desde": desde},
    ).first()
    return None if fila is None else Aviso(*fila)


def _manejar(conexion: Connection, aviso: Aviso, regla: ReglaDelWorker) -> str:
    if aviso.topic == TemaDeOutbox.EVENT_INGESTED:
        if aviso.event_id is None:
            raise ValueError(f"el aviso {aviso.id} de evento ingerido no dice cuál")
        return str(agrupar(conexion, aviso.event_id, regla.agrupacion))
    if aviso.topic == TemaDeOutbox.SEQUENCE_GAP:
        return str(
            revisar_hueco(
                conexion, aviso.id, aviso.device_id, aviso.payload, regla.margen_del_hueco
            )
        )
    raise TemaSinManejador(aviso.topic)


def _contar_intento(conexion: Connection, fila_id: int, *, publicado: bool) -> None:
    """Sube `attempts` siempre, y marca `published_at` sólo si el manejador terminó.

    `attempts` sube también cuando todo salió bien, porque es lo que es: cuántas veces se
    intentó. Una fila publicada con `attempts` en tres dice que costó tres intentos, y eso es
    un dato que se pierde si sólo se cuentan los fracasos.
    """
    marca = ", published_at = now()" if publicado else ""
    conexion.execute(
        text(f"update outbox set attempts = attempts + 1{marca} where id = :i"), {"i": fila_id}
    )
