"""Los tres números con los que se decide si esto sirve: incidentes por 1.000 km
monitoreados, tiempo de respuesta y tasa de confirmación.

Son el último punto de la fase 3 del plan, y el que decide si las otras fases midieron algo.
Cuatro decisiones, y están en el
[ADR 036](../../../docs/adr/036-los-indicadores-se-calculan-sobre-el-turno.md):

1. **La unidad es el turno, no el día ni el evento.** La ventana elige turnos por
   `started_at`, y numerador y denominador salen del **mismo** conjunto de turnos. Contar
   eventos por `occurred_at` y kilómetros por viaje con cortes distintos da una razón entre
   dos poblaciones que no se corresponden: el turno que empieza a las 23:00 pone sus eventos
   en un día y sus kilómetros en dos.
2. **La tasa no viaja nunca sin su cobertura**, que es el
   [ADR 016](../../../docs/adr/016-incidentes-por-mil-kilometros-monitoreados.md) y acá es una
   propiedad del tipo y no una recomendación: `per_1000km` vive al lado de
   `coverage`, y vale `null` —no cero— cuando no hubo kilómetros monitoreados que dividir.
3. **El tiempo de respuesta se mide hasta el acuse**, sólo sobre los casos que tuvieron uno,
   y en percentiles. Un promedio sobre diez casos de un minuto y uno de catorce horas dice
   setenta y seis minutos, que no le pasó a nadie.
4. **La tasa de confirmación se calcula sólo sobre los veredictos.** `confirmed_true` contra
   `false_alarm`: un caso cerrado por el barrido o uno que el conductor no contestó no son
   opiniones sobre el detector, y meterlos en el denominador contesta otra pregunta.

**La URL va en español y el JSON en inglés**, como el resto de `ops-api`.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query
from pydantic import BaseModel
from sqlalchemy import Connection, Row, text

from ..shared import Conexion, ErrorDeServicio

VENTANA_POR_OMISION = timedelta(days=7)
VENTANA_MAXIMA = timedelta(days=366)
"""Un año y un día. No es una restricción de la base sino de la pantalla: pedir cinco años
de turnos en una petición sincrónica es un `timeout` disfrazado de reporte."""

SIN_CONDUCTOR = "sin-conductor"
"""La llave de los turnos cuyo `driver_ref` no resolvió contra ningún conductor. Se agrupan
aparte y se muestran: un turno sin conductor identificado es un problema de datos maestros, y
esconderlo dentro de la flota es perder justo el dato que dice que hay que arreglarlo."""

INCIDENTES = ("drowsiness", "distraction")
"""Qué cuenta como incidente. Las otras cuatro familias del contrato son observabilidad,
interacción, operación y salud: un `camera_obstructed` no es algo que le pasó a un conductor,
es algo que le pasó al equipo, y sumarlo al numerador haría que tapar la cámara **subiera**
la cifra, que es exactamente lo que el ADR 016 vino a cerrar."""


class Agrupacion(StrEnum):
    FLOTA = "flota"
    CONDUCTOR = "conductor"
    EQUIPO = "equipo"


_LLAVES: dict[Agrupacion, tuple[str, str]] = {
    Agrupacion.FLOTA: ("'flota'", "null::text"),
    Agrupacion.CONDUCTOR: (f"coalesce(t.driver_id::text, '{SIN_CONDUCTOR}')", "d.name"),
    Agrupacion.EQUIPO: ("t.device_id", "v.plate"),
}
"""Por cada agrupación, la expresión de la llave y la de su etiqueta. Se interpolan en el
SQL y es seguro porque salen de este diccionario y no de la petición: lo que llega del
cliente es un valor del enum, y FastAPI rechaza cualquier otra cosa con un 422."""


class VentanaInvalida(ErrorDeServicio):
    estado = 422
    tipo = "ventana-invalida"
    titulo = "Esa ventana de fechas no se puede calcular"


class Monitoreo(BaseModel):
    """Los kilómetros, y cuántos de ellos el detector estaba mirando."""

    shifts: int
    distance_km: float
    monitored_km: float
    coverage: float | None
    """Monitoreado sobre recorrido. `null` si no hubo viajes cerrados: una cobertura de 0%
    y una cobertura que todavía no existe no son lo mismo, y un cero dice que el equipo
    estaba ciego cuando lo que pasa es que nadie terminó un viaje."""


class Deteccion(BaseModel):
    """El numerador, y la métrica principal del MVP."""

    incidents: int
    drowsiness: int
    distraction: int
    per_1000km: float | None
    """Incidentes por cada 1.000 km **monitoreados**. `null` cuando no hay denominador, que
    es la respuesta honesta: dividir por cero no da cero, y un cero acá se lee como «no pasó
    nada» cuando lo que pasó es que no se midió."""


class Atencion(BaseModel):
    """Qué tan rápido alguien dijo «lo estoy atendiendo yo»."""

    cases: int
    acknowledged: int
    unattended: int
    """Cerrados por el barrido sin que nadie los acusara (ADR 031). No tienen tiempo de
    respuesta y no se cuentan como un cero rapidísimo: se cuentan acá, que es donde duelen."""

    p50_s: int | None
    p90_s: int | None
    """Segundos entre `opened_at` y `acknowledged_at`, en percentiles y no en promedio."""


class Confirmacion(BaseModel):
    """De lo que una persona sí alcanzó a juzgar, cuánto era verdad."""

    confirmed_true: int
    false_alarm: int
    rate: float | None
    """`confirmed_true` sobre la suma de los dos. `null` si nadie emitió un veredicto todavía."""

    driver_unreachable: int
    device_fault: int
    duplicate: int
    expired: int
    pending: int
    """Los cinco que no son veredicto, contados aparte porque explican el tamaño de la
    muestra: una tasa del 100% sobre dos casos de cuarenta no es una tasa."""


class Indicador(BaseModel):
    key: str
    label: str | None
    monitoring: Monitoreo
    detection: Deteccion
    attention: Atencion
    confirmation: Confirmacion


class Ventana(BaseModel):
    """De qué turnos se trata todo lo demás: los que empezaron entre estos dos instantes.

    Va en la respuesta y no sólo en la URL porque los dos extremos tienen valor por
    omisión, y un número por 1.000 km sin saber de qué semana es no es un número."""

    start: datetime
    end: datetime


class Indicadores(BaseModel):
    group_by: Agrupacion
    window: Ventana
    rows: list[Indicador]


_CONTEOS = ",\n               ".join(
    f"count(*) filter (where e.family = '{familia}') as {familia}" for familia in INCIDENTES
)
"""Las dos familias del numerador, escritas una sola vez: la constante manda sobre el SQL y no
al revés, y así agregar una familia no deja la mitad de la consulta contando la lista vieja."""

_EXPOSICION = f"""
    turnos as (
        select s.id, s.driver_id, s.device_id
          from shifts s
         where s.started_at >= :desde and s.started_at < :hasta
           and (cast(:equipo as text) is null or s.device_id = cast(:equipo as text))
           and (cast(:conductor as uuid) is null or s.driver_id = cast(:conductor as uuid))
    ),
    kilometros as (
        select p.shift_id,
               sum(p.distance_km) as distance_km,
               sum(p.monitored_distance_km) as monitored_km
          from trips p join turnos on turnos.id = p.shift_id
         where p.ended_at is not null
         group by p.shift_id
    ),
    eventos as (
        select e.shift_id,
               {_CONTEOS}
          from events e join turnos on turnos.id = e.shift_id
         group by e.shift_id
    )
"""
"""Los kilómetros sólo cuentan viajes **cerrados**: `monitored_distance_km` llega con el
`trip_end`, así que un viaje en curso tiene distancia nula y sumarlo no agrega nada —pero
contarlo como un viaje con cero kilómetros sí bajaría la cobertura de la flota a mitad de
turno, cada vez que alguien mira la pantalla."""


def _consulta(agrupacion: Agrupacion) -> str:
    """La consulta entera, con la llave del agrupamiento puesta en los tres lugares.

    Es una sola consulta y no tres porque los tres bloques se agrupan por la misma llave y
    comparten el conjunto de turnos: calcularlos por separado abriría la puerta a que la
    exposición y la atención salgan de ventanas distintas, que es precisamente el error que
    el ADR 036 evita.
    """
    llave, etiqueta = _LLAVES[agrupacion]
    return f"""
with {_EXPOSICION},
    exposicion as (
        select {llave} as key,
               max({etiqueta}) as label,
               count(*) as shifts,
               coalesce(sum(k.distance_km), 0) as distance_km,
               coalesce(sum(k.monitored_km), 0) as monitored_km,
               coalesce(sum(n.drowsiness), 0) as drowsiness,
               coalesce(sum(n.distraction), 0) as distraction
          from turnos t
          left join kilometros k on k.shift_id = t.id
          left join eventos n on n.shift_id = t.id
          left join drivers d on d.id = t.driver_id
          left join devices q on q.device_id = t.device_id
          left join vehicles v on v.id = q.vehicle_id
         group by 1
    ),
    atencion as (
        select {llave} as key,
               count(*) as cases,
               count(*) filter (where c.acknowledged_at is not null) as acknowledged,
               count(*) filter (
                   where c.acknowledged_at is null and c.state = 'auto_closed'
               ) as unattended,
               percentile_disc(0.5) within group (
                   order by extract(epoch from c.acknowledged_at - c.opened_at)
               ) as p50_s,
               percentile_disc(0.9) within group (
                   order by extract(epoch from c.acknowledged_at - c.opened_at)
               ) as p90_s,
               count(*) filter (where c.resolution_code = 'confirmed_true') as confirmed_true,
               count(*) filter (where c.resolution_code = 'false_alarm') as false_alarm,
               count(*) filter (
                   where c.resolution_code = 'driver_unreachable'
               ) as driver_unreachable,
               count(*) filter (where c.resolution_code = 'device_fault') as device_fault,
               count(*) filter (where c.resolution_code = 'duplicate') as duplicate,
               count(*) filter (where c.resolution_code = 'expired') as expired,
               count(*) filter (where c.resolution_code is null) as pending
          from cases c
          join turnos t on t.id = c.shift_id
         group by 1
    )
select coalesce(e.key, a.key) as key,
       e.label,
       coalesce(e.shifts, 0) as shifts,
       coalesce(e.distance_km, 0) as distance_km,
       coalesce(e.monitored_km, 0) as monitored_km,
       coalesce(e.drowsiness, 0) as drowsiness,
       coalesce(e.distraction, 0) as distraction,
       coalesce(a.cases, 0) as cases,
       coalesce(a.acknowledged, 0) as acknowledged,
       coalesce(a.unattended, 0) as unattended,
       a.p50_s,
       a.p90_s,
       coalesce(a.confirmed_true, 0) as confirmed_true,
       coalesce(a.false_alarm, 0) as false_alarm,
       coalesce(a.driver_unreachable, 0) as driver_unreachable,
       coalesce(a.device_fault, 0) as device_fault,
       coalesce(a.duplicate, 0) as duplicate,
       coalesce(a.expired, 0) as expired,
       coalesce(a.pending, 0) as pending
  from exposicion e
  full join atencion a on a.key = e.key
 order by coalesce(e.monitored_km, 0) desc, key
"""


def _con_zona(valor: datetime | None, campo: str) -> datetime | None:
    """Rechaza un instante sin zona en vez de adivinarle una.

    Pydantic acepta `2026-12-01T00:00` y devuelve un `datetime` ingenuo, y mezclarlo con el
    `datetime.now(UTC)` del otro extremo es un `TypeError` —un 500 por un parámetro de URL—.
    Ponerle UTC a la fuerza sería peor que el 500: acá son las cinco de la tarde cuando en UTC
    son las diez de la noche, así que «desde la medianoche» mediría la ventana corrida cinco
    horas y la pantalla no tendría cómo notarlo. Un instante sin zona es una pregunta
    incompleta, y la respuesta correcta es decirlo.
    """
    if valor is None or valor.tzinfo is not None:
        return valor
    raise VentanaInvalida(f"`{campo}` tiene que traer la zona horaria, por ejemplo `Z` o `-05:00`")


def _razon(numerador: object, denominador: object, escala: float = 1.0) -> float | None:
    """`None` y no cero cuando no hay con qué dividir. Es la regla del ADR 016 puesta en una
    función, para que ninguno de los tres indicadores la olvide por su cuenta.

    Convierte a `float` porque `sum()` sobre un `bigint` vuelve de Postgres como `numeric`, y
    `Decimal * float` es un `TypeError`: el primer indicador reventaría en producción."""
    divisor = float(denominador)  # type: ignore[arg-type]
    if divisor <= 0:
        return None
    return round(float(numerador) * escala / divisor, 4)  # type: ignore[arg-type]


def _fila(fila: Row[Any]) -> Indicador:
    return Indicador(
        key=fila.key,
        label=fila.label,
        monitoring=Monitoreo(
            shifts=int(fila.shifts),
            distance_km=round(float(fila.distance_km), 2),
            monitored_km=round(float(fila.monitored_km), 2),
            coverage=_razon(float(fila.monitored_km), float(fila.distance_km)),
        ),
        detection=Deteccion(
            incidents=int(fila.drowsiness) + int(fila.distraction),
            drowsiness=int(fila.drowsiness),
            distraction=int(fila.distraction),
            per_1000km=_razon(
                int(fila.drowsiness) + int(fila.distraction),
                fila.monitored_km,
                escala=1000.0,
            ),
        ),
        attention=Atencion(
            cases=int(fila.cases),
            acknowledged=int(fila.acknowledged),
            unattended=int(fila.unattended),
            p50_s=None if fila.p50_s is None else int(fila.p50_s),
            p90_s=None if fila.p90_s is None else int(fila.p90_s),
        ),
        confirmation=Confirmacion(
            confirmed_true=int(fila.confirmed_true),
            false_alarm=int(fila.false_alarm),
            rate=_razon(fila.confirmed_true, fila.confirmed_true + fila.false_alarm),
            driver_unreachable=int(fila.driver_unreachable),
            device_fault=int(fila.device_fault),
            duplicate=int(fila.duplicate),
            expired=int(fila.expired),
            pending=int(fila.pending),
        ),
    )


def rutas() -> APIRouter:
    enrutador = APIRouter(tags=["indicadores"])

    @enrutador.get(
        "/indicadores",
        summary="Incidentes por 1.000 km monitoreados, respuesta y confirmación",
        response_model=Indicadores,
        responses={422: {"description": "Esa ventana de fechas no se puede calcular"}},
    )
    def indicadores(
        conexion: Annotated[Connection, Conexion],
        desde: Annotated[
            datetime | None,
            Query(description="Turnos que empezaron desde acá. Por omisión, hace siete días."),
        ] = None,
        hasta: Annotated[
            datetime | None, Query(description="Exclusivo. Por omisión, ahora.")
        ] = None,
        agrupar: Annotated[Agrupacion, Query()] = Agrupacion.FLOTA,
        equipo: Annotated[str | None, Query(description="El `device_id` del turno.")] = None,
        conductor: Annotated[UUID | None, Query(description="El `id` del conductor.")] = None,
    ) -> Indicadores:
        """Una sola consulta, agrupada por turno y después por la llave que se pidió.

        Un turno cuenta entero en la ventana en la que **empezó**, y eso es deliberado: el
        que arranca a las 23:00 pone todos sus kilómetros y todos sus eventos del mismo lado
        del corte. Repartirlo por `occurred_at` partiría el numerador sin partir el
        denominador, y la razón de los dos dejaría de significar algo.
        """
        fin = _con_zona(hasta, "hasta") or datetime.now(UTC)
        inicio = _con_zona(desde, "desde") or fin - VENTANA_POR_OMISION
        if inicio >= fin:
            raise VentanaInvalida("`desde` tiene que ser anterior a `hasta`")
        if fin - inicio > VENTANA_MAXIMA:
            raise VentanaInvalida(f"la ventana no puede pasar de {VENTANA_MAXIMA.days} días")

        filas = conexion.execute(
            text(_consulta(agrupar)),
            {
                "desde": inicio,
                "hasta": fin,
                "equipo": equipo,
                "conductor": conductor,
            },
        ).all()
        return Indicadores(
            group_by=agrupar,
            window=Ventana(start=inicio, end=fin),
            rows=[_fila(fila) for fila in filas],
        )

    return enrutador
