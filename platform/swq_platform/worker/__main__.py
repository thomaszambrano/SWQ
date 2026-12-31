"""El proceso del worker: `uv run python -m swq_platform.worker`.

Un proceso y no un comando de un planificador (ADR 029). Lo único que hace este módulo es
armar las tres cosas que el lazo necesita —el motor, la regla y una forma de pedirle que
pare— y salirse del medio.

**`SIGTERM` no mata la fila en curso.** El orquestador manda `SIGTERM` y espera; acá eso
levanta la bandera y el lazo termina la pasada que está haciendo. Como cada fila va en su
propia transacción, lo peor que puede pasar es que una fila quede sin procesar y se procese
al arrancar de nuevo. Matar el proceso a mitad de una transacción tendría el mismo efecto,
pero con un `rollback` en el log de Postgres por cada despliegue.
"""

from __future__ import annotations

import logging
import signal
from types import FrameType

from ..shared.basedatos import crear_motor
from ..shared.configuracion import desde_el_entorno
from ..shared.registro import configurar
from .lazo import correr
from .reglas import ReglaDelWorker

log = logging.getLogger(__name__)

SERVICIO = "worker"


def main() -> None:
    config = desde_el_entorno(SERVICIO)
    configurar(config)
    regla = ReglaDelWorker.desde_el_entorno()
    motor = crear_motor()

    parando = False

    def pedir_que_pare(numero: int, marco: FrameType | None) -> None:
        nonlocal parando
        parando = True
        log.info("se pidió parar", extra={"senal": signal.Signals(numero).name})

    for senal in (signal.SIGTERM, signal.SIGINT):
        signal.signal(senal, pedir_que_pare)

    log.info(
        "worker arriba",
        extra={
            "ventana_min": regla.agrupacion.ventana.total_seconds() / 60,
            "tope_min": regla.agrupacion.tope.total_seconds() / 60,
            "eventos_para_escalar": regla.agrupacion.eventos_para_escalar,
            "intervalo_s": regla.intervalo_s,
        },
    )
    try:
        correr(motor, regla, parar=lambda: parando)
    finally:
        motor.dispose()
        log.info("worker abajo")


if __name__ == "__main__":  # pragma: no cover
    main()
