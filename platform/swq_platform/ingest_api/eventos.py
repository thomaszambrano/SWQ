"""`POST /v1/eventos`: el único endpoint que escribe evidencia.

El lote se acepta **por evento** y no entero (ADR 028). Un lote que se rechaza completo
porque uno de sus doscientos eventos venía mal es un lote que el equipo va a reintentar
igual, con el mismo evento malo adentro, hasta que se le llene el outbox y empiece a
descartar lo bueno (ADR 020). Por eso la respuesta tiene tres listas y no un «ok»:

- `accepted` — guardados, o ya estaban. El equipo los borra de su outbox.
- `rejected` — malos de forma permanente. El equipo también los borra, y por eso van con
  su razón: reintentarlos no cambia nada y guardarlos para siempre tampoco.
- Lo que no aparece en ninguna de las dos **no se procesó**, y el equipo lo reencola.

Un duplicado va en `accepted`. Es lo que hace que la entrega «al menos una vez» del equipo
no duplique nada ni pierda nada: si un duplicado no volviera en `accepted`, el equipo lo
reencolaría para siempre.

Lo que esta ruta decide, y que está escrito abajo con su razón:

1. **De dónde sale `device_id`** — del token, nunca del sobre. El del sobre se compara.
2. **Qué se guarda crudo** — un tipo desconocido; un tipo conocido con datos inválidos se
   rechaza (`swq_contracts.ingest`).
3. **Qué pasa con un hueco en `seq`** — se reporta al `outbox`, porque un hueco es
   evidencia de pérdida y nadie más lo va a notar.
4. **Quién abre el turno** — el equipo, con su `shift_id`; de quién es el turno lo resuelve
   la consola, y la ingesta no puede tocar esa columna (ADR 024).
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING, Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ValidationError
from sqlalchemy import Connection, func, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError

from swq_contracts import (
    DeviceFaultReported,
    Event,
    Heartbeat,
    ShiftEnd,
    ShiftStart,
    TripEnd,
    TripStart,
)
from swq_contracts.ingest import UnknownEvent, parse

from ..db.enums import TemaDeOutbox
from ..db.modelos import Evento, EventoDesconocido, Outbox, SaludDeEquipo, Turno, Viaje
from ..shared import Conexion, ErrorDeServicio
from .identidad import Autenticado, Equipo

if TYPE_CHECKING:  # pragma: no cover
    from ..shared.configuracion import Configuracion

log = logging.getLogger(__name__)


class CuerpoIlegible(ErrorDeServicio):
    """No es JSON, o no es un arreglo. No se rechaza por evento porque no hay eventos que
    separar todavía: lo que llegó no se puede ni recorrer."""

    estado = 400
    tipo = "cuerpo-ilegible"
    titulo = "El cuerpo no es un arreglo JSON"


class LoteDemasiadoLargo(ErrorDeServicio):
    """Más eventos de los que entran en un lote. El tope es por evento y no por bytes
    —ése lo pone `TopeDeCuerpo`— porque lo que cuesta acá es la transacción, no la red."""

    estado = 413
    tipo = "lote-demasiado-largo"
    titulo = "El lote trae demasiados eventos"


# ------------------------------------------------------------------- lo que sale afuera


class Rechazado(BaseModel):
    """Un evento que no entró, con lo necesario para que el equipo lo identifique y lo
    borre. `indice` es la posición en el lote: es lo único que existe siempre, porque un
    evento tan malo que no se puede parsear tampoco tiene un `event_id` confiable."""

    indice: int
    event_id: str | None = None
    type: str
    detail: str
    errores: list[dict[str, Any]] = []


class Recibo(BaseModel):
    """La respuesta del lote. Los contadores no son decoración: son la diferencia entre
    «el equipo reintenta demasiado» y «el servidor pierde», y sin ellos las dos se ven
    igual desde afuera."""

    accepted: list[str]
    rejected: list[Rechazado]
    stored: int
    """Guardados ahora. `len(accepted) - stored` son los que ya estaban."""
    unknown: int
    """De tipo desconocido, guardados crudos. Un número que sube significa que hay firmware
    más nuevo que este servidor."""


# ------------------------------------------------------------------ el reparto del lote


@dataclass(slots=True)
class _Reparto:
    """El lote ya clasificado, antes de tocar la base."""

    conocidos: list[tuple[int, Event]] = field(default_factory=list)
    """Con su posición en el lote: un rechazo que aparece recién al escribir —una `seq`
    repetida, que sólo la base puede ver— necesita decir cuál de los doscientos fue."""
    desconocidos: list[tuple[UnknownEvent, str]] = field(default_factory=list)
    rechazados: list[Rechazado] = field(default_factory=list)


def _repartir(crudos: list[str], device_id: str) -> _Reparto:
    """Clasifica cada elemento del lote sin escribir nada.

    Se hace entero antes de la primera escritura para que el rechazo de un evento no deje a
    medias el guardado de los demás: lo que se escribe después es un solo lote de filas
    buenas, en una sola transacción.
    """
    reparto = _Reparto()
    for indice, crudo in enumerate(crudos):
        try:
            evento = parse(crudo)
        except ValidationError as error:
            reparto.rechazados.append(
                Rechazado(
                    indice=indice,
                    event_id=_event_id_declarado(crudo),
                    type="urn:swq:error:evento-invalido",
                    detail="un tipo conocido con datos inválidos se rechaza; no se guarda a medias",
                    errores=_sin_la_entrada(error.errors()),
                )
            )
            continue
        except (ValueError, TypeError):  # JSON válido pero no un objeto de evento
            reparto.rechazados.append(
                Rechazado(
                    indice=indice,
                    type="urn:swq:error:evento-ilegible",
                    detail="el elemento no es un objeto de evento",
                )
            )
            continue

        if isinstance(evento, UnknownEvent):
            reparto.desconocidos.append((evento, crudo))
            continue
        if evento.device_id != device_id:
            # Se rechaza y se registra con los dos identificadores. No se "corrige" al del
            # token: un evento atribuido a quien no lo mandó es peor que uno que no entró.
            log.warning(
                "un equipo afirma ser otro",
                extra={"device_id": device_id, "claimed_device_id": evento.device_id},
            )
            reparto.rechazados.append(
                Rechazado(
                    indice=indice,
                    event_id=str(evento.event_id),
                    type="urn:swq:error:equipo-suplantado",
                    detail="el `device_id` del sobre no es el del token",
                )
            )
            continue
        reparto.conocidos.append((indice, evento))
    return reparto


def _elementos(cuerpo: bytes) -> list[str]:
    """Los elementos del arreglo, **cada uno con su texto original**.

    `json.loads` del arreglo entero daría diccionarios, y de un diccionario no se puede
    recuperar el texto que lo produjo: una vuelta por `dict` y de vuelta a JSON ya reordena
    claves y normaliza números. Para un evento de tipo desconocido eso no sirve —lo que se
    guarda tiene que ser lo que llegó, byte por byte—, así que el arreglo se recorre con
    `raw_decode`, que devuelve dónde terminó cada elemento.
    """
    try:
        texto = cuerpo.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CuerpoIlegible("el cuerpo no es UTF-8") from error

    decodificador = json.JSONDecoder()
    posicion = _saltar(texto, 0)
    if posicion >= len(texto) or texto[posicion] != "[":
        raise CuerpoIlegible("se espera un arreglo JSON de eventos")
    posicion = _saltar(texto, posicion + 1)

    piezas: list[str] = []
    if posicion < len(texto) and texto[posicion] == "]":
        return piezas
    while True:
        try:
            _, fin = decodificador.raw_decode(texto, posicion)
        except json.JSONDecodeError as error:
            raise CuerpoIlegible(f"JSON inválido en la posición {posicion}") from error
        piezas.append(texto[posicion:fin])
        posicion = _saltar(texto, fin)
        if posicion >= len(texto):
            raise CuerpoIlegible("el arreglo no cierra")
        if texto[posicion] == ",":
            posicion = _saltar(texto, posicion + 1)
            continue
        if texto[posicion] == "]":
            return piezas
        raise CuerpoIlegible(f"se esperaba `,` o `]` en la posición {posicion}")


def _saltar(texto: str, desde: int) -> int:
    while desde < len(texto) and texto[desde] in " \t\n\r":
        desde += 1
    return desde


def _event_id_declarado(crudo: str) -> str | None:
    """El `event_id` que el elemento dice tener, sin confiar en que sea válido."""
    try:
        datos = json.loads(crudo)
    except json.JSONDecodeError:
        return None
    valor = datos.get("event_id") if isinstance(datos, dict) else None
    return valor if isinstance(valor, str) else None


def _sin_la_entrada(errores: Any) -> list[dict[str, Any]]:
    """Dónde falló y por qué, nunca qué venía ahí (ADR 026)."""
    return [
        {
            "loc": [str(parte) for parte in falla.get("loc", ())],
            "type": falla.get("type", ""),
            "msg": falla.get("msg", ""),
        }
        for falla in errores
    ]


# ------------------------------------------------------------- el turno y el viaje locales


def _asegurar_turnos(
    conexion: Connection, conocidos: list[tuple[int, Event]], device_id: str
) -> None:
    """Crea las filas de `shifts` que los eventos del lote referencian.

    Hace falta porque `events.shift_id` es una llave foránea: sin la fila del turno, el
    evento no entra. Y el turno no siempre viene en el mismo lote que su `shift_start` —el
    equipo pudo haberlo entregado antes, o haberlo perdido—, así que cuando no está, se
    crea un turno mínimo con la hora del evento más temprano.

    **La ingesta no llena `driver_id` y no puede** (ADR 024): de quién es el turno lo decide
    la consola. Y si el `shift_start` llega después de que este turno mínimo ya existe, el
    `on conflict do nothing` deja `driver_ref` en nulo: la ingesta no tiene `update` sobre
    esa columna, y dárselo sería dejar que un equipo mal configurado reescriba a quién
    pertenece un turno ajeno. El dato no se pierde —está en el payload del evento
    `shift_start`, que sí se guardó—; reconciliarlo es trabajo del worker, que es quien
    puede escribir ahí.
    """
    filas: dict[UUID, dict[str, Any]] = {}
    for _, evento in conocidos:
        if evento.shift_id is None:
            continue
        fila = filas.setdefault(
            evento.shift_id,
            {
                "id": evento.shift_id,
                "device_id": device_id,
                "started_at": evento.occurred_at,
                "driver_ref": None,
                "identification_method": None,
            },
        )
        fila["started_at"] = min(fila["started_at"], evento.occurred_at)
        if isinstance(evento.payload, ShiftStart):
            fila["started_at"] = evento.occurred_at
            fila["driver_ref"] = evento.payload.driver_ref
            fila["identification_method"] = str(evento.payload.method)
    if filas:
        conexion.execute(
            insert(Turno).on_conflict_do_nothing(index_elements=["id"]), list(filas.values())
        )

    for _, evento in conocidos:
        if isinstance(evento.payload, ShiftEnd) and evento.shift_id is not None:
            # `where ended_at is null` para que un reintento no mueva la hora de cierre:
            # el primer `shift_end` que llegó es el que vale.
            conexion.execute(
                text(
                    "update shifts set ended_at = :t, end_reason = :r "
                    "where id = :i and ended_at is null"
                ),
                {"t": evento.occurred_at, "r": str(evento.payload.reason), "i": evento.shift_id},
            )


def _asegurar_viajes(conexion: Connection, conocidos: list[tuple[int, Event]]) -> None:
    """Lo mismo para `trips`. El contrato ya garantiza que un `trip_id` viene con su
    `shift_id`, así que acá no hay que decidir a qué turno pertenece."""
    filas: dict[UUID, dict[str, Any]] = {}
    for _, evento in conocidos:
        if evento.trip_id is None or evento.shift_id is None:
            continue
        fila = filas.setdefault(
            evento.trip_id,
            {
                "id": evento.trip_id,
                "shift_id": evento.shift_id,
                "started_at": evento.occurred_at,
                "odometer_start_km": None,
            },
        )
        fila["started_at"] = min(fila["started_at"], evento.occurred_at)
        if isinstance(evento.payload, TripStart):
            fila["started_at"] = evento.occurred_at
            fila["odometer_start_km"] = evento.payload.odometer_km
    if filas:
        conexion.execute(
            insert(Viaje).on_conflict_do_nothing(index_elements=["id"]), list(filas.values())
        )

    for _, evento in conocidos:
        if isinstance(evento.payload, TripEnd) and evento.trip_id is not None:
            conexion.execute(
                text(
                    "update trips set ended_at = :t, distance_km = :d, "
                    "monitored_distance_km = :m, duration_s = :s, odometer_end_km = :o "
                    "where id = :i and ended_at is null"
                ),
                {
                    "t": evento.occurred_at,
                    "d": evento.payload.distance_km,
                    "m": evento.payload.monitored_distance_km,
                    "s": evento.payload.duration_s,
                    "o": evento.payload.odometer_km,
                    "i": evento.trip_id,
                },
            )


# ----------------------------------------------------------------------- guardar eventos


def _fila_de_evento(evento: Event, device_id: str, ahora: datetime) -> dict[str, Any]:
    """`received_at` y `clock_skew_ms` se llenan acá, que es el único punto del sistema que
    tiene un reloj confiable. `occurred_at` no se corrige nunca: corregirlo borraría la
    evidencia de que el reloj del equipo estaba mal."""
    return {
        "event_id": evento.event_id,
        "device_id": device_id,
        "seq": evento.seq,
        "schema_version": evento.schema_version,
        "occurred_at": evento.occurred_at,
        "uptime_ms": evento.uptime_ms,
        "received_at": ahora,
        "clock_skew_ms": int((ahora - evento.occurred_at).total_seconds() * 1000),
        "detector_version": evento.detector_version,
        "thresholds_version": evento.thresholds_version,
        "kind": evento.kind,
        "family": str(evento.family),
        "severity": str(evento.severity),
        "shift_id": evento.shift_id,
        "trip_id": evento.trip_id,
        "episode_id": evento.episode_id,
        "payload": evento.payload.model_dump(mode="json"),
    }


def _guardar_eventos(
    conexion: Connection, conocidos: list[tuple[int, Event]], device_id: str, ahora: datetime
) -> tuple[list[UUID], list[Rechazado]]:
    """Guarda el lote y devuelve qué se guardó ahora y qué rechazó la base.

    `on conflict (event_id) do nothing` es la idempotencia: el mismo evento diez veces se
    guarda una, y lo que vuelve en `returning` son sólo los nuevos. Los que no vuelven ya
    estaban, y también se aceptan.

    El camino rápido es un solo `insert` con todas las filas. Lo que no puede atrapar es una
    violación de `(device_id, seq)` con un `event_id` distinto —firmware que reusó una
    secuencia—, porque ésa no es el conflicto declarado y aborta la sentencia entera. De ahí
    el `savepoint`: si el lote completo falla, se rehace fila por fila y sólo cae la mala.
    Es el patrón de siempre, rápido cuando todo está bien y exacto cuando no.
    """
    if not conocidos:
        return [], []
    filas = [_fila_de_evento(evento, device_id, ahora) for _, evento in conocidos]
    orden = insert(Evento).on_conflict_do_nothing(index_elements=["event_id"])
    try:
        with conexion.begin_nested():
            guardados = list(conexion.execute(orden.returning(Evento.event_id), filas).scalars())
        return guardados, []
    except IntegrityError:
        log.warning(
            "el lote no entró de una; se reintenta fila por fila",
            extra={"device_id": device_id, "eventos": len(filas)},
        )

    guardados = []
    rechazados = []
    for (indice, evento), fila in zip(conocidos, filas, strict=True):
        try:
            with conexion.begin_nested():
                uno = conexion.execute(orden.returning(Evento.event_id), [fila]).scalars().all()
            guardados.extend(uno)
        except IntegrityError as error:
            restriccion = _restriccion(error)
            tipo = _TIPOS_DE_RESTRICCION.get(restriccion, "evento-rechazado")
            log.warning(
                "la base rechazó un evento",
                extra={
                    "device_id": device_id,
                    "seq": evento.seq,
                    "restriccion": restriccion or "?",
                },
            )
            rechazados.append(
                Rechazado(
                    indice=indice,
                    event_id=str(evento.event_id),
                    type=f"urn:swq:error:{tipo}",
                    detail=_DETALLES_DE_RESTRICCION.get(
                        restriccion, "la base rechazó el evento y reintentarlo no cambia nada"
                    ),
                )
            )
    return guardados, rechazados


_TIPOS_DE_RESTRICCION = {"uq_events_device_id_seq": "seq-repetida"}
_DETALLES_DE_RESTRICCION = {
    "uq_events_device_id_seq": (
        "ya hay otro evento de este equipo con esa `seq`. Una secuencia reusada rompe la "
        "detección de huecos, que es cómo se ve la pérdida"
    )
}


def _restriccion(error: IntegrityError) -> str:
    """El nombre de la restricción que falló, o `""` si psycopg no lo trae.

    Vacío y no `None` porque el nombre se usa como llave de dos diccionarios con su valor
    por omisión, y `""` no es el nombre de ninguna restricción.
    """
    diagnostico = getattr(error.orig, "diag", None)
    nombre = getattr(diagnostico, "constraint_name", None)
    return str(nombre) if nombre else ""


def _guardar_desconocidos(
    conexion: Connection, desconocidos: list[tuple[UnknownEvent, str]], device_id: str
) -> None:
    """Guarda crudo lo que este servidor no entiende, sin reserializar.

    La idempotencia va por `claimed_event_id`: es el `event_id` que acuñó el equipo, único
    globalmente por ser un UUIDv7, y el índice único parcial lo usa como llave. Un evento
    desconocido **sin** `event_id` se duplicaría al reintentar, y se acepta ese costo: un
    evento sin identificador ya está mal más allá de ser nuevo, y perderlo sería peor.
    """
    if not desconocidos:
        return
    filas = [
        {
            "device_id": device_id,
            "claimed_device_id": evento.device_id,
            "claimed_event_id": evento.event_id,
            "kind": evento.kind,
            "family": evento.family,
            "raw_json": crudo,
        }
        for evento, crudo in desconocidos
    ]
    log.info(
        "eventos de tipo desconocido",
        extra={
            "device_id": device_id,
            "tipos": sorted({evento.kind for evento, _ in desconocidos}),
        },
    )
    conexion.execute(
        insert(EventoDesconocido).on_conflict_do_nothing(
            index_elements=["claimed_event_id"],
            index_where=text("claimed_event_id is not null"),
        ),
        filas,
    )


# -------------------------------------------------------- el outbox, la salud, los huecos


def _anunciar(conexion: Connection, guardados: list[UUID], device_id: str) -> None:
    """Un aviso por evento nuevo, en la misma transacción que lo aceptó.

    Es el outbox del servidor: si el worker está caído, un evento aceptado no se pierde ni
    se queda sin convertirse en caso. Va sólo por los nuevos, así que un lote reintentado no
    vuelve a anunciar nada.
    """
    if not guardados:
        return
    conexion.execute(
        insert(Outbox),
        [
            {
                "topic": str(TemaDeOutbox.EVENT_INGESTED),
                "event_id": identificador,
                "device_id": device_id,
                "payload": {},
            }
            for identificador in guardados
        ],
    )


def _actualizar_salud(
    conexion: Connection, conocidos: list[tuple[int, Event]], device_id: str, ahora: datetime
) -> None:
    """Una fila por equipo con lo último que se sabe de él.

    `last_seen_at` es la hora del servidor y no la del evento: la pregunta que esta tabla
    contesta es «qué equipos llevan callados demasiado tiempo», y con la hora del equipo un
    reloj adelantado se vería despierto para siempre.

    `greatest` en el `do update` evita que un lote viejo que llega tarde haga retroceder el
    último visto, que es cómo un equipo apagado aparecería vivo.
    """
    fila: dict[str, Any] = {"device_id": device_id, "last_seen_at": ahora}
    latidos = [evento for _, evento in conocidos if isinstance(evento.payload, Heartbeat)]
    if latidos:
        ultimo = max(latidos, key=lambda evento: evento.occurred_at)
        latido = ultimo.payload
        assert isinstance(latido, Heartbeat)
        fila |= {
            "last_heartbeat_at": ultimo.occurred_at,
            "uptime_s": latido.uptime_s,
            "storage_free_mb": latido.storage_free_mb,
            "pending_events": latido.pending_events,
            "monitoring_state": str(latido.monitoring_state),
            "battery_pct": latido.battery_pct,
        }
    fallas = [evento for _, evento in conocidos if isinstance(evento.payload, DeviceFaultReported)]
    if fallas:
        ultima = max(fallas, key=lambda evento: evento.occurred_at)
        falla = ultima.payload
        assert isinstance(falla, DeviceFaultReported)
        fila |= {"last_fault": str(falla.fault), "last_fault_at": ultima.occurred_at}

    orden = insert(SaludDeEquipo).values(fila)
    conexion.execute(
        orden.on_conflict_do_update(
            index_elements=["device_id"],
            set_={
                **{
                    columna: orden.excluded[columna]
                    for columna in fila
                    if columna not in ("device_id", "last_seen_at")
                },
                "last_seen_at": func.greatest(
                    SaludDeEquipo.last_seen_at, orden.excluded.last_seen_at
                ),
                "updated_at": func.now(),
            },
        )
    )


def _reportar_huecos(conexion: Connection, device_id: str, seqs: list[int]) -> None:
    """Un hueco en `seq` es evidencia de pérdida, y nadie más lo va a notar.

    Se mira alrededor de lo que acaba de entrar: entre el `seq` anterior más alto que ya
    estaba y el más bajo del lote, y adentro del rango del lote. Un hueco por debajo de eso
    ya se reportó cuando llegó el lote de entonces.

    Un hueco se puede llenar después —un lote viejo que llega tarde es exactamente eso—, así
    que lo que se escribe es «faltaba este rango a esta hora» y no «se perdió». El worker
    vuelve a mirar antes de alertar; por eso además no se repite el aviso si ya hay uno sin
    publicar para el mismo rango, que es lo que haría un lote reintentado.
    """
    if not seqs:
        return
    menor, mayor = min(seqs), max(seqs)
    presentes = set(
        conexion.execute(
            text("select seq from events where device_id = :d and seq between :lo and :hi"),
            {"d": device_id, "lo": menor, "hi": mayor},
        ).scalars()
    )
    faltantes = [s for s in range(menor, mayor + 1) if s not in presentes]

    anterior = conexion.execute(
        text("select max(seq) from events where device_id = :d and seq < :lo"),
        {"d": device_id, "lo": menor},
    ).scalar()
    if anterior is not None and anterior + 1 < menor:
        faltantes = list(range(anterior + 1, menor)) + faltantes

    for desde, hasta in _tramos(faltantes):
        ya_avisado = conexion.execute(
            text(
                "select 1 from outbox where topic = :t and device_id = :d "
                "and published_at is null and payload ->> 'desde' = :desde "
                "and payload ->> 'hasta' = :hasta"
            ),
            {
                "t": str(TemaDeOutbox.SEQUENCE_GAP),
                "d": device_id,
                "desde": str(desde),
                "hasta": str(hasta),
            },
        ).first()
        if ya_avisado is not None:
            continue
        log.warning(
            "hueco en la secuencia",
            extra={"device_id": device_id, "desde": desde, "hasta": hasta},
        )
        conexion.execute(
            insert(Outbox).values(
                topic=str(TemaDeOutbox.SEQUENCE_GAP),
                device_id=device_id,
                payload={"desde": desde, "hasta": hasta, "faltan": hasta - desde + 1},
            )
        )


def _tramos(faltantes: list[int]) -> list[tuple[int, int]]:
    """Agrupa números consecutivos en rangos: `[4, 5, 6, 9]` → `[(4, 6), (9, 9)]`.

    Por rangos y no por número suelto porque una pérdida de conexión de una hora son miles
    de `seq` seguidos, y mil filas de outbox para un solo hecho es cómo se inunda la cola
    que después tiene que leer el worker.
    """
    tramos: list[tuple[int, int]] = []
    for numero in sorted(faltantes):
        if tramos and numero == tramos[-1][1] + 1:
            tramos[-1] = (tramos[-1][0], numero)
        else:
            tramos.append((numero, numero))
    return tramos


# -------------------------------------------------------------------------------- la ruta


async def _cuerpo_crudo(peticion: Request) -> bytes:
    """El cuerpo tal como llego, sin pasar por el parser de FastAPI.

    Declarar el cuerpo como `bytes` en la firma no alcanza: con `Content-Type:
    application/json` FastAPI parsea primero y valida despues, asi que lo que llega a la
    firma es una lista y la validacion contra `bytes` falla con un 422 antes de entrar al
    endpoint. El texto original de cada evento hace falta —`unknown_events.raw_json` guarda
    lo que llego byte por byte—, asi que el cuerpo se lee de la peticion.

    Es `async` aunque el endpoint sea sincrono (ADR 025), y las dos cosas son correctas:
    leer el cuerpo es E/S no bloqueante y es exactamente lo que va en el bucle de eventos;
    las consultas del endpoint son bloqueantes y van en el pool de hilos. FastAPI permite
    la mezcla en ese sentido.
    """
    return await peticion.body()


CuerpoCrudo = Depends(_cuerpo_crudo)

_CUERPO_EN_OPENAPI = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "array",
                    "title": "Lote de eventos",
                    "description": (
                        "Un arreglo de eventos del contrato v1. Un elemento con un `kind` "
                        "que este servidor no conoce se guarda crudo en vez de rechazarse."
                    ),
                    "items": {"type": "object"},
                }
            }
        },
    }
}
"""El esquema del cuerpo escrito a mano, porque el cuerpo se lee crudo y FastAPI no tiene
de donde deducirlo. Sin esto, la documentacion mostraria un endpoint sin cuerpo.
"""


def rutas() -> APIRouter:
    enrutador = APIRouter(tags=["ingesta"])

    @enrutador.post(
        "/eventos",
        summary="Recibe un lote de eventos de un equipo",
        response_model=Recibo,
        openapi_extra=_CUERPO_EN_OPENAPI,
        responses={
            400: {"description": "El cuerpo no es un arreglo JSON"},
            401: {"description": "Sin credencial, no sirve, o el token venció"},
            403: {"description": "El equipo está revocado: no reintentar"},
            413: {"description": "El lote trae demasiados eventos, o demasiados bytes"},
        },
    )
    def ingerir(
        peticion: Request,
        cuerpo: Annotated[bytes, CuerpoCrudo],
        equipo: Annotated[Autenticado, Equipo],
        conexion: Annotated[Connection, Conexion],
    ) -> Recibo:
        """El lote entero en una transacción, y el `device_id` del token.

        Una sola transacción y no una por evento: con una por evento, un lote cortado a
        mitad dejaría guardados los eventos pares y faltando los impares, y los huecos de
        `seq` que eso produce son indistinguibles de pérdida real en el equipo — que es
        justo la señal que todo este diseño existe para no ensuciar.
        """
        configuracion: Configuracion = peticion.app.state.config
        crudos = _elementos(cuerpo)
        if len(crudos) > configuracion.maximo_de_eventos_por_lote:
            raise LoteDemasiadoLargo(
                f"{len(crudos)} eventos en un lote; el tope es "
                f"{configuracion.maximo_de_eventos_por_lote}",
                maximo=configuracion.maximo_de_eventos_por_lote,
                recibidos=len(crudos),
            )
        if not crudos:
            log.warning("lote vacío", extra={"device_id": equipo.device_id})
            return Recibo(accepted=[], rejected=[], stored=0, unknown=0)

        reparto = _repartir(crudos, equipo.device_id)
        ahora = conexion.execute(text("select now()")).scalar_one()

        _asegurar_turnos(conexion, reparto.conocidos, equipo.device_id)
        _asegurar_viajes(conexion, reparto.conocidos)
        guardados, rechazados_por_la_base = _guardar_eventos(
            conexion, reparto.conocidos, equipo.device_id, ahora
        )
        _guardar_desconocidos(conexion, reparto.desconocidos, equipo.device_id)
        _anunciar(conexion, guardados, equipo.device_id)
        _actualizar_salud(conexion, reparto.conocidos, equipo.device_id, ahora)

        caidos = {rechazado.event_id for rechazado in rechazados_por_la_base}
        aceptados = [
            str(evento.event_id)
            for _, evento in reparto.conocidos
            if str(evento.event_id) not in caidos
        ]
        aceptados += [
            evento.event_id for evento, _ in reparto.desconocidos if evento.event_id is not None
        ]
        _reportar_huecos(
            conexion,
            equipo.device_id,
            [evento.seq for _, evento in reparto.conocidos if str(evento.event_id) not in caidos],
        )

        return Recibo(
            accepted=aceptados,
            rejected=reparto.rechazados + rechazados_por_la_base,
            stored=len(guardados),
            unknown=len(reparto.desconocidos),
        )

    return enrutador
