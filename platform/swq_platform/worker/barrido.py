"""El barrido del reloj: cerrar los casos que nadie atendió (ADR 031).

Esto no entra por el outbox, y no es un descuido. Una fila del outbox la escribe alguien en
la misma transacción que hizo el efecto; que un caso venza su plazo no lo hace nadie, es
algo que deja de pasar. A las 10:05 no hay autor, no hay transacción y no hay quien encole
nada, y sin embargo el caso crítico abierto a las 10:00 lleva cinco minutos vencido.

Lo que el barrido hace es lo único que una consulta no puede hacer: **cambiar de estado
exactamente una vez**. Que la cola de la consola muestre lo vencido es un `where`; que el
caso abandonado se cierre, quede contado como `auto_closed` y aparezca fechado en la
auditoría, no.

El cierre pasa por `swq_cerrar_caso_por_vencimiento`, una función `security definer` que la
migración 0005 crea y que sólo el worker puede ejecutar. No es un rodeo: el worker no tiene
`update` sobre `resolved_at`, `state` ni `resolution_code`, y no debería tenerlo —con esos
tres grants podría resolver cualquier caso con cualquier código—. Postgres no sabe
restringir valores con un `grant`, pero sí sabe adjuntar el privilegio a una función, y el
cuerpo de ésta es la restricción: cierra `auto_closed`/`expired`, sólo si nadie tocó el
caso, y nada más.

Las condiciones van **adentro** de la función además de en la consulta que elige candidatos.
Por eso dos workers corriendo a la vez no cierran dos veces: al segundo no le coincide
ninguna fila y la función devuelve `false`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy import text

if TYPE_CHECKING:  # pragma: no cover
    from uuid import UUID

    from sqlalchemy import Connection, Engine

    from .reglas import ReglaDelWorker

log = logging.getLogger(__name__)


@dataclass(slots=True)
class Barrida:
    """Lo que hizo un barrido. Se registra y, en pruebas, se afirma contra ella."""

    revisados: int = 0
    cerrados: int = 0

    @property
    def vacia(self) -> bool:
        return self.revisados == 0


def barrer(motor: Engine, regla: ReglaDelWorker, *, ahora: datetime | None = None) -> Barrida:
    """Cierra por vencimiento los casos abandonados, cada uno en su transacción.

    `ahora` entra por parámetro para que una prueba no tenga que esperar doce horas. En
    producción no se pasa: el corte sale del reloj del proceso, y la función lo vuelve a
    comparar contra la base.
    """
    momento = datetime.now(UTC) if ahora is None else ahora
    corte = momento - regla.barrido.tope_de_abandono
    barrida = Barrida()
    with motor.begin() as conexion:
        candidatos = _abandonados(conexion, corte, regla.barrido.casos_por_barrido)
    for caso in candidatos:
        barrida.revisados += 1
        with motor.begin() as conexion:
            if _cerrar(conexion, caso, corte):
                barrida.cerrados += 1
    if barrida.cerrados:
        log.warning(
            "casos cerrados por vencimiento",
            extra={"cerrados": barrida.cerrados, "revisados": barrida.revisados},
        )
    return barrida


def _abandonados(conexion: Connection, corte: datetime, tope: int) -> list[UUID]:
    """Los casos que nadie tocó y cuyo plazo venció hace más de `tope_de_abandono`.

    Un caso sin plazo no vence: `sla_due_at` nulo queda fuera, y no por omisión. El plazo lo
    pone el worker al abrir (ADR 030), así que un caso sin él es uno que alguien editó a
    mano, y adivinar cuándo debía atenderse sería inventarlo.

    Se eligen en una consulta aparte y no en un `update ... returning` porque el cierre no
    es un `update`: es una llamada a función por caso. El `order by` es por plazo para que,
    cuando el tope corte, lo que quede sea lo menos viejo.
    """
    filas = conexion.execute(
        text(
            "select id from cases "
            "where resolved_at is null and state = 'open' and assigned_to is null "
            "and acknowledged_at is null and sla_due_at is not null and sla_due_at < :corte "
            "order by sla_due_at limit :tope"
        ),
        {"corte": corte, "tope": tope},
    ).scalars()
    return list(filas)


def _cerrar(conexion: Connection, caso: UUID, corte: datetime) -> bool:
    """`true` si esta llamada fue la que lo cerró.

    `false` no es un error: es que entre el `select` y el `update` alguien tomó el caso, o
    que otro worker llegó primero. Las dos cosas son el resultado correcto.
    """
    cerrado = conexion.execute(
        text("select swq_cerrar_caso_por_vencimiento(:caso, :corte)"),
        {"caso": caso, "corte": corte},
    ).scalar_one()
    if not cerrado:
        log.info("el caso dejó de estar abandonado antes de cerrarlo", extra={"case_id": str(caso)})
    return bool(cerrado)
