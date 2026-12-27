"""La cola de casos y el detalle de uno. La pantalla principal de la consola.

Dos endpoints de lectura, y tres decisiones que no son obvias (ADR 032):

1. **La severidad manda sobre el plazo.** Lo intuitivo es ordenar por `sla_due_at` —lo que
   está a punto de vencer primero—, y eso pone un `info` vencido hace dos horas arriba de un
   `critical` que vence en cuatro minutos. El plazo mide una promesa nuestra; la severidad
   mide lo que puede pasarle a alguien a 90 km/h. Primero la severidad, después el plazo, y
   `overdue` viaja como bandera y como filtro, no como criterio de orden.
2. **Se pagina por llave y no por desplazamiento.** Un `offset` sobre una cola que alguien
   está trabajando se corre: entre la página 1 y la 2 el worker abrió dos casos críticos,
   todo bajó dos lugares, y la página 2 repite lo que ya se vio y se salta lo que no. La
   llave es `(severidad, vencimiento, id)`, que es exactamente el orden.
3. **No hay total.** Un `count(*)` sobre la cola filtrada es un segundo recorrido completo
   para un número que envejece antes de llegar a la pantalla, y que además no sirve de nada
   para trabajar una cola: lo que hace falta es qué sigue, no cuántos faltan.

El filtro por omisión —sin `estado`— es `resolved_at is null`, y no es una comodidad: es
exactamente el predicado del índice parcial `ix_cases_abiertos`, así que la consulta que la
consola hace cada pocos segundos se resuelve contra un índice del tamaño de la cola abierta
y no del histórico entero.

**La URL va en español y el JSON en inglés.** La ruta y sus parámetros son prosa del
proyecto (`/v1/casos?estado=open`); los campos del cuerpo son los de la tabla, y
renombrarlos a mitad de camino sólo agrega un diccionario de traducción que alguien va a
desincronizar. Los **valores** son siempre el vocabulario del esquema.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Path, Query
from pydantic import BaseModel
from sqlalchemy import Connection, Row, text

from swq_contracts import Severity

from ..db.enums import ORDEN_DE_SEVERIDAD, EstadoDeCaso
from ..shared import Conexion, ErrorDeServicio

LIMITE = 50
LIMITE_MAXIMO = 200

_RANGO_DESCONOCIDO = len(ORDEN_DE_SEVERIDAD)

_RANGO = (
    "case c.severity "
    + " ".join(
        f"when '{severidad}' then {rango}"
        for rango, severidad in enumerate(reversed(ORDEN_DE_SEVERIDAD))
    )
    + f" else {_RANGO_DESCONOCIDO} end"
)
"""El `order by` de la severidad, armado desde `ORDEN_DE_SEVERIDAD` y no a mano.

Hace falta porque `severity` es texto y el orden alfabético dice `critical < info <
warning`, que es casi el inverso del que importa. Una severidad que el orden no conozca cae
al final en vez de reventar, igual que en el worker: una cola mal ordenada se nota y se
arregla; una cola que no carga deja a la central sin pantalla.

Se interpola en el SQL y no se pasa como parámetro a propósito, y es seguro porque los
valores salen de un enum del contrato, no de la petición."""

_VENCIMIENTO = "coalesce(c.sla_due_at, 'infinity'::timestamptz)"
"""Un caso sin plazo va al final de su severidad. Con `'infinity'` y no con `nulls last`
porque la llave de paginación es una comparación de filas —`(a, b, c) > (:a, :b, :c)`— y
una fila con un `null` adentro no se compara: devuelve `null`, que no es `true`, y la
paginación se detendría en el primer caso sin plazo."""

_SELECCION = f"""
    select
        c.id,
        c.opened_at,
        c.state,
        c.severity,
        c.shift_id,
        c.trip_id,
        c.assigned_to,
        c.acknowledged_at,
        c.sla_due_at,
        (c.sla_due_at is not null and c.sla_due_at < now()) as overdue,
        s.device_id,
        v.plate,
        d.name as driver_name,
        s.driver_ref,
        (select count(*) from case_events ce where ce.case_id = c.id) as event_count,
        {_RANGO} as rank
    from cases c
    left join shifts s on s.id = c.shift_id
    left join devices e on e.device_id = s.device_id
    left join vehicles v on v.id = e.vehicle_id
    left join drivers d on d.id = s.driver_id
"""
"""Las uniones son todas `left` y no es por prudencia: un caso puede no tener turno —el
worker abre casos de eventos sin `shift_id`—, un turno puede no tener conductor resuelto
(`driver_id` nulo con `driver_ref` puesto, que es un problema de datos maestros y no una
razón para esconder el caso), y un equipo puede no tener vehículo asignado. Con `inner
join`, cada uno de esos tres huecos borraría el caso de la cola, que es la forma más
silenciosa de perder trabajo."""


class CursorInvalido(ErrorDeServicio):
    """El `desde` no salió de esta API. Se rechaza con 400 en vez de ignorarse: un cursor
    que no se entiende y se trata como «desde el principio» hace que la consola repita la
    primera página para siempre sin que nadie vea un error."""

    estado = 400
    tipo = "cursor-invalido"
    titulo = "El cursor no tiene forma de cursor"


class CasoNoExiste(ErrorDeServicio):
    estado = 404
    tipo = "caso-no-existe"
    titulo = "No existe un caso con ese identificador"


class CasoEnLaCola(BaseModel):
    """Un caso como lo muestra la cola: con lo que hace falta para decidir y para llamar.

    Trae `device_id`, `plate` y el conductor porque la acción que sigue a mirar la cola es
    marcarle a alguien, y una pantalla que obliga a abrir el detalle para saber a quién
    llamar convierte cada caso en dos peticiones.
    """

    id: UUID
    opened_at: datetime
    state: str
    severity: str
    shift_id: UUID | None
    trip_id: UUID | None
    assigned_to: str | None
    acknowledged_at: datetime | None
    sla_due_at: datetime | None
    overdue: bool
    device_id: str | None
    plate: str | None
    driver_name: str | None
    driver_ref: str | None
    event_count: int


class Pagina(BaseModel):
    """Una página de la cola y por dónde seguir."""

    cases: list[CasoEnLaCola]
    next: str | None = None
    """El cursor de la página siguiente, o nulo cuando ésta fue la última.

    Viene puesto siempre que la página salió llena, así que puede haber un `next` que
    devuelva cero casos: saber que no hay más cuesta una consulta más, y gastarla en cada
    página para ahorrar la última es el peor reparto posible."""


class EventoDelCaso(BaseModel):
    """La evidencia: lo que mandó el equipo, tal cual, sin reinterpretar.

    El `payload` viaja entero porque es lo que el operador necesita para decidir si una
    detección es real —cuántos milisegundos duró el cierre, con qué confianza, con qué
    calidad de monitoreo— y recortarlo acá sería el servidor opinando sobre evidencia.
    """

    event_id: UUID
    seq: int
    occurred_at: datetime
    kind: str
    family: str
    severity: str
    payload: dict[str, Any]
    added_at: datetime


class ActividadDelCaso(BaseModel):
    """Una línea de la auditoría. `actor` nulo es el sistema: un cierre por vencimiento no
    lo hizo nadie (ADR 031)."""

    at: datetime
    actor: str | None
    action: str
    from_state: str | None
    to_state: str | None
    note: str | None


class DetalleDelCaso(CasoEnLaCola):
    """El caso con todo lo que le pasó. Es la pantalla a la que se llega desde la cola."""

    resolved_at: datetime | None
    resolution_code: str | None
    cause: str | None
    notes: str | None
    events: list[EventoDelCaso]
    activity: list[ActividadDelCaso]


class _Llave(BaseModel):
    """Dónde quedó el recorrido: el valor exacto de las tres columnas del `order by`."""

    rank: int
    vence: str
    """ISO 8601, o `infinity` para un caso sin plazo. Texto y no `datetime` porque
    `infinity` es un valor legítimo de `timestamptz` que ningún `datetime` representa."""
    caso: UUID

    def cifrar(self) -> str:
        crudo = f"{self.rank}|{self.vence}|{self.caso}".encode()
        return base64.urlsafe_b64encode(crudo).decode().rstrip("=")


INFINITO = "infinity"


def _descifrar(cursor: str) -> _Llave:
    """El cursor es opaco pero no secreto: va en base64 para que nadie lo arme a mano y lo
    mande con un `rank` que la consulta no espera, no porque esconda nada."""
    relleno = "=" * (-len(cursor) % 4)
    try:
        crudo = base64.urlsafe_b64decode(cursor + relleno).decode()
    except (binascii.Error, UnicodeDecodeError, ValueError) as error:
        raise CursorInvalido("no es base64url") from error
    partes = crudo.split("|")
    if len(partes) != 3:
        raise CursorInvalido("se esperaban tres campos")
    rango, vence, caso = partes
    try:
        numero = int(rango)
    except ValueError as error:
        raise CursorInvalido("el primer campo no es un entero") from error
    if not 0 <= numero <= _RANGO_DESCONOCIDO:
        raise CursorInvalido("el primer campo no es un rango de severidad")
    if vence != INFINITO:
        try:
            datetime.fromisoformat(vence)
        except ValueError as error:
            raise CursorInvalido("el segundo campo no es una fecha") from error
    try:
        identificador = UUID(caso)
    except ValueError as error:
        raise CursorInvalido("el tercer campo no es un identificador de caso") from error
    return _Llave(rank=numero, vence=vence, caso=identificador)


def _llave_de(fila: Row[Any]) -> _Llave:
    vence = fila.sla_due_at.isoformat() if fila.sla_due_at is not None else INFINITO
    return _Llave(rank=fila.rank, vence=vence, caso=fila.id)


def _en_la_cola(fila: Row[Any]) -> CasoEnLaCola:
    return CasoEnLaCola.model_validate(dict(fila._mapping))


def _condiciones(
    estado: list[EstadoDeCaso] | None,
    severidad: list[Severity] | None,
    vencidos: bool | None,
    equipo: str | None,
    desde: _Llave | None,
) -> tuple[list[str], dict[str, Any]]:
    """Los `where` y sus parámetros. Cada filtro se agrega o no, y ninguno se interpola."""
    condiciones: list[str] = []
    parametros: dict[str, Any] = {}

    if estado is None:
        # Sin filtro explícito, la cola es lo que falta por atender, y este predicado es
        # literalmente el del índice parcial `ix_cases_abiertos`.
        condiciones.append("c.resolved_at is null")
    else:
        condiciones.append("c.state = any(:estados)")
        parametros["estados"] = [str(uno) for uno in estado]

    if severidad is not None:
        condiciones.append("c.severity = any(:severidades)")
        parametros["severidades"] = [str(una) for una in severidad]

    if vencidos is True:
        condiciones.append("c.sla_due_at < now()")
    elif vencidos is False:
        condiciones.append("(c.sla_due_at is null or c.sla_due_at >= now())")

    if equipo is not None:
        condiciones.append("s.device_id = :equipo")
        parametros["equipo"] = equipo

    if desde is not None:
        condiciones.append(
            f"({_RANGO}, {_VENCIMIENTO}, c.id) > "
            "(:rango, cast(:vence as timestamptz), cast(:caso as uuid))"
        )
        parametros |= {"rango": desde.rank, "vence": desde.vence, "caso": str(desde.caso)}

    return condiciones, parametros


def rutas() -> APIRouter:
    enrutador = APIRouter(tags=["casos"])

    @enrutador.get(
        "/casos",
        summary="La cola de casos, por severidad y plazo",
        response_model=Pagina,
        responses={400: {"description": "El cursor no tiene forma de cursor"}},
    )
    def listar(
        conexion: Annotated[Connection, Conexion],
        estado: Annotated[
            list[EstadoDeCaso] | None,
            Query(description="Sin esto, los que siguen abiertos."),
        ] = None,
        severidad: Annotated[list[Severity] | None, Query()] = None,
        vencidos: Annotated[
            bool | None,
            Query(description="Sólo los que ya pasaron su plazo, o sólo los que no."),
        ] = None,
        equipo: Annotated[str | None, Query(description="El `device_id` del turno.")] = None,
        desde: Annotated[str | None, Query(description="El `next` de la página anterior.")] = None,
        limite: Annotated[int, Query(ge=1, le=LIMITE_MAXIMO)] = LIMITE,
    ) -> Pagina:
        """Una sola consulta. El orden es `(severidad, vencimiento, id)` y el cursor es ese
        mismo trío, así que la página siguiente empieza exactamente donde terminó ésta aunque
        entretanto hayan entrado veinte casos nuevos más graves.

        Lo que la llave **no** arregla: un caso que sube de severidad a mitad del recorrido
        salta hacia atrás y no vuelve a aparecer. Es el precio de ordenar por una columna que
        cambia, y es mucho más barato que el del `offset`, donde cada inserción descoloca
        todas las páginas siguientes.
        """
        llave = _descifrar(desde) if desde is not None else None
        condiciones, parametros = _condiciones(estado, severidad, vencidos, equipo, llave)
        consulta = (
            _SELECCION
            + " where "
            + " and ".join(condiciones)
            + f" order by rank, {_VENCIMIENTO}, c.id limit :limite"
        )
        filas = conexion.execute(text(consulta), parametros | {"limite": limite}).all()
        return Pagina(
            cases=[_en_la_cola(fila) for fila in filas],
            next=_llave_de(filas[-1]).cifrar() if len(filas) == limite else None,
        )

    @enrutador.get(
        "/casos/{caso}",
        summary="Un caso con su evidencia y su auditoría",
        response_model=DetalleDelCaso,
        responses={404: {"description": "No existe un caso con ese identificador"}},
    )
    def detalle(
        conexion: Annotated[Connection, Conexion],
        caso: Annotated[UUID, Path(description="El `id` del caso.")],
    ) -> DetalleDelCaso:
        """Tres consultas en una conexión, y no una con dos `join`.

        Con un solo `join` a `case_events` y a `case_activities`, un caso de ocho eventos y
        seis líneas de auditoría devuelve cuarenta y ocho filas y la aplicación tiene que
        deshacer el producto cartesiano. Tres consultas sobre índices son más baratas que
        eso y mucho más fáciles de leer.
        """
        return detalle_de(conexion, caso)

    return enrutador


def detalle_de(conexion: Connection, caso: UUID) -> DetalleDelCaso:
    """El caso entero. Está acá afuera porque lo devuelven dos cosas: el `GET` del detalle y
    cada una de las transiciones (ADR 035), que terminan devolviendo el caso como quedó
    para que la pantalla no tenga que pedirlo otra vez."""
    fila = conexion.execute(text(_SELECCION + " where c.id = :caso"), {"caso": caso}).one_or_none()
    if fila is None:
        raise CasoNoExiste(f"no hay ningún caso con id {caso}")
    completo = conexion.execute(
        text(
            "select c.resolved_at, c.resolution_code, c.cause, c.notes "
            "from cases c where c.id = :caso"
        ),
        {"caso": caso},
    ).one()
    return DetalleDelCaso(
        **_en_la_cola(fila).model_dump(),
        **dict(completo._mapping),
        events=_eventos(conexion, caso),
        activity=_actividad(conexion, caso),
    )


def _eventos(conexion: Connection, caso: UUID) -> list[EventoDelCaso]:
    """En el orden en que pasaron, que es el orden en que se leen.

    Por `occurred_at` y después por `seq`: el reloj del equipo puede repetir un instante
    —dos eventos en el mismo milisegundo— y `seq` es lo único monótono que manda el equipo,
    así que desempata sin inventar un orden."""
    filas = conexion.execute(
        text(
            "select e.event_id, e.seq, e.occurred_at, e.kind, e.family, e.severity, "
            "e.payload, ce.added_at "
            "from case_events ce join events e on e.event_id = ce.event_id "
            "where ce.case_id = :caso order by e.occurred_at, e.seq"
        ),
        {"caso": caso},
    ).all()
    return [EventoDelCaso.model_validate(dict(fila._mapping)) for fila in filas]


def _actividad(conexion: Connection, caso: UUID) -> list[ActividadDelCaso]:
    """Por `at` y después por `id`: dos acciones del mismo `now()` —el `opened` y el
    `event_added` de la apertura van en la misma transacción— tienen que salir en el orden
    en que se escribieron, y eso lo dice la secuencia, no el reloj."""
    filas = conexion.execute(
        text(
            "select at, actor, action, from_state, to_state, note from case_activities "
            "where case_id = :caso order by at, id"
        ),
        {"caso": caso},
    ).all()
    return [ActividadDelCaso.model_validate(dict(fila._mapping)) for fila in filas]
