"""Lo que una persona le hace a un caso: tomarlo, soltarlo, acusarlo, resolverlo, cerrarlo
y anotarlo.

Este módulo es delgado a propósito. **Las reglas no están acá**: están en seis funciones
`security definer` de la base, y la consola ni siquiera tiene `update` sobre `cases`
([ADR 035](../../../docs/adr/035-el-caso-cambia-de-estado-por-una-funcion-no-por-un-update.md)).
Lo que queda de este lado es la forma de la petición, el actor —que sale de la sesión y
nunca del cuerpo— y la traducción de lo que la función contestó a un `problem+json`.

Que las reglas estén allá no es una preferencia de estilo. Con `update` sobre nueve columnas
de `cases` e `insert` sobre `case_activities`, una máquina de estados escrita en Python es
una convención: cualquier `update cases set state = 'closed'` la salta, y nada obliga a que
la fila de auditoría se escriba. Las dos reglas que el `PLAN.md` pide quedan así:

- **No se puede cerrar sin motivo**, porque a `closed` sólo se llega desde `resolved` y a
  `resolved` no se llega sin `resolution_code`. No hay un `if` que lo compruebe.
- **Ni asignado a dos personas**, porque asignar bloquea la fila y compara contra el dueño
  que vio la pantalla. Dos clics simultáneos se serializan y el segundo recibe un 409.

**Cada transición devuelve el caso completo**, con su evidencia y su auditoría: lo que sigue
a tomar un caso es mirarlo, y una segunda petición para eso es un viaje que no hace falta.

**La URL va en español y el JSON en inglés**, como el resto de `ops-api`.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Path
from pydantic import BaseModel, Field
from sqlalchemy import Connection, text

from ..db.enums import CodigoDeResolucion
from ..shared import Conexion, ErrorDeServicio
from .casos import CasoNoExiste, DetalleDelCaso, detalle_de
from .identidad import Autenticado, Operador

LARGO_DE_CAUSA = 200
"""Lo que mide la columna `cause`. Validarlo acá es la diferencia entre un 422 que dice qué
pasó y un 500 por una restricción de la base."""

LARGO_DE_NOTA = 4000
"""La columna es `text` y no tiene límite. Éste es del endpoint: una nota de operación es un
párrafo, y un cuerpo de diez megabytes en una tabla append-only no se puede deshacer."""


class TransicionInvalida(ErrorDeServicio):
    """El caso no está en un estado desde el que esto se pueda hacer: cerrar uno que no se
    resolvió, acusar uno que nadie tomó, resolver uno que ya está cerrado.

    Es un 409 y no un 422: el cuerpo está bien, lo que no está es el caso. Y casi siempre
    significa que la pantalla está vieja —alguien más lo movió—, así que la consola lo que
    tiene que hacer es recargar, no corregir lo que mandó."""

    estado = 409
    tipo = "transicion-invalida"
    titulo = "El caso no está en un estado desde el que se pueda hacer esto"


class CasoDeOtro(ErrorDeServicio):
    """Lo tiene alguien más, o dejó de tenerlo quien la pantalla creía.

    Éste es el que evita que dos personas trabajen el mismo caso: la petición dice a quién
    creía asignado el caso, y si la base dice otra cosa no se escribe nada."""

    estado = 409
    tipo = "caso-de-otro"
    titulo = "El caso lo tiene otro operador"


class OperadorInvalido(ErrorDeServicio):
    """A quien se le quiere asignar no existe o está revocado.

    Del actor se encarga la sesión; esto pasa cuando se asigna **a** alguien que se fue."""

    estado = 422
    tipo = "operador-invalido"
    titulo = "Ese operador no existe o está revocado"


class CodigoInvalido(ErrorDeServicio):
    """`expired` es el código del barrido (ADR 031), y nadie lo escribe a mano: un cierre
    humano que dijera «venció» sería un cierre humano disfrazado de abandono."""

    estado = 422
    tipo = "codigo-de-resolucion-invalido"
    titulo = "Ese código de resolución no lo puede poner una persona"


class NotaVacia(ErrorDeServicio):
    estado = 422
    tipo = "nota-vacia"
    titulo = "La nota no puede estar vacía"


_ERRORES: dict[str, type[ErrorDeServicio]] = {
    "no-existe": CasoNoExiste,
    "estado-invalido": TransicionInvalida,
    "otro-dueno": CasoDeOtro,
    "operador-invalido": OperadorInvalido,
    "codigo-invalido": CodigoInvalido,
    "nota-vacia": NotaVacia,
}
"""Lo que contesta la función, traducido. Las claves son el vocabulario de la base y por eso
van sin tildes: viajan en un `return` de plpgsql, no en una pantalla."""


class ErrorDesconocido(ErrorDeServicio):
    """La función contestó algo que este módulo no sabe traducir, que sólo puede pasar si
    una migración agregó una respuesta y nadie la mapeó acá. Es un 500 porque es un error
    nuestro, no de quien pidió."""

    estado = 500
    tipo = "error-interno"
    titulo = "Error interno"


def _transicion(conexion: Connection, llamada: str, **parametros: object) -> None:
    """Ejecuta una de las seis funciones y levanta si no dijo `ok`.

    Que esto levante en vez de devolver es lo que hace que ninguna respuesta se pueda
    ignorar: un `if` olvidado en cualquiera de los seis endpoints sería un 200 sobre un caso
    que no se movió.
    """
    respuesta = conexion.execute(text(f"select {llamada}"), parametros).scalar_one()
    if respuesta == "ok":
        return
    error = _ERRORES.get(str(respuesta))
    if error is None:
        raise ErrorDesconocido(f"la base contestó {respuesta!r}")
    raise error(f"{llamada.split('(')[0]} contestó {respuesta}")


class Asignacion(BaseModel):
    """A quién se le asigna, y a quién creía la pantalla que estaba asignado."""

    assigned_to: str | None = None
    """Omitido, a quien pide. Tomar un caso es el caso común y no merece repetir el propio
    nombre en el cuerpo."""

    if_assigned_to: str | None = None
    """El dueño que la pantalla vio, y la razón de ser de este cuerpo. Omitido significa «lo
    vi libre», que es lo que hace que dos clics simultáneos no terminen los dos en 200: el
    segundo encuentra que ya tiene dueño y recibe un 409.

    Quitarle el caso a alguien exige nombrarlo acá, y por eso el campo existe: sin él,
    asignar un caso que ya tiene dueño es un 409 y nunca un robo silencioso."""

    note: str | None = Field(default=None, max_length=LARGO_DE_NOTA)


class Resolucion(BaseModel):
    """Por qué se resuelve. El código es obligatorio, y ahí está «no se cierra sin motivo»."""

    resolution_code: CodigoDeResolucion
    cause: str | None = Field(default=None, max_length=LARGO_DE_CAUSA)
    note: str | None = Field(default=None, max_length=LARGO_DE_NOTA)


class Nota(BaseModel):
    note: str = Field(min_length=1, max_length=LARGO_DE_NOTA)


class SoloNota(BaseModel):
    """El cuerpo de las transiciones que no necesitan nada: acusar, cerrar, soltar."""

    note: str | None = Field(default=None, max_length=LARGO_DE_NOTA)


_RESPUESTAS: dict[int | str, dict[str, Any]] = {
    404: {"description": "No existe un caso con ese identificador"},
    409: {"description": "El caso no está en ese estado, o lo tiene otro operador"},
}

_CASO = Path(description="El `id` del caso.")


def rutas() -> APIRouter:
    enrutador = APIRouter(tags=["transiciones"])

    @enrutador.post(
        "/casos/{caso}/asignacion",
        summary="Tomar un caso, o asignárselo a alguien",
        response_model=DetalleDelCaso,
        responses=_RESPUESTAS,
    )
    def asignar(
        conexion: Annotated[Connection, Conexion],
        operador: Annotated[Autenticado, Operador],
        caso: Annotated[UUID, _CASO],
        cuerpo: Annotated[Asignacion | None, Body()] = None,
    ) -> DetalleDelCaso:
        cuerpo = cuerpo or Asignacion()
        _transicion(
            conexion,
            "swq_asignar_caso(:caso, :actor, :a, :desde, :nota)",
            caso=caso,
            actor=operador.operator_id,
            a=cuerpo.assigned_to or operador.operator_id,
            desde=cuerpo.if_assigned_to,
            nota=cuerpo.note,
        )
        return detalle_de(conexion, caso)

    @enrutador.delete(
        "/casos/{caso}/asignacion",
        summary="Devolver un caso a la cola",
        response_model=DetalleDelCaso,
        responses=_RESPUESTAS,
    )
    def soltar(
        conexion: Annotated[Connection, Conexion],
        operador: Annotated[Autenticado, Operador],
        caso: Annotated[UUID, _CASO],
        cuerpo: Annotated[SoloNota | None, Body()] = None,
    ) -> DetalleDelCaso:
        """Cualquier operador puede soltar el caso de otro, y queda escrito quién lo hizo.

        No es un descuido: sin roles no hay a quién pedirle permiso, y que sólo el dueño
        pueda soltar deja los casos de quien se fue a su casa atrapados hasta que los cierre
        el barrido. Lo que se elige es que la operación sea visible.
        """
        _transicion(
            conexion,
            "swq_soltar_caso(:caso, :actor, :nota)",
            caso=caso,
            actor=operador.operator_id,
            nota=cuerpo.note if cuerpo else None,
        )
        return detalle_de(conexion, caso)

    @enrutador.post(
        "/casos/{caso}/acuse",
        summary="Acusar que se está atendiendo",
        response_model=DetalleDelCaso,
        responses=_RESPUESTAS,
    )
    def acusar(
        conexion: Annotated[Connection, Conexion],
        operador: Annotated[Autenticado, Operador],
        caso: Annotated[UUID, _CASO],
        cuerpo: Annotated[SoloNota | None, Body()] = None,
    ) -> DetalleDelCaso:
        """Esto sí exige ser el dueño: dice «lo estoy atendiendo yo», y eso no lo puede
        decir alguien por otro. Es lo que para el reloj del tiempo de respuesta."""
        _transicion(
            conexion,
            "swq_acusar_caso(:caso, :actor, :nota)",
            caso=caso,
            actor=operador.operator_id,
            nota=cuerpo.note if cuerpo else None,
        )
        return detalle_de(conexion, caso)

    @enrutador.post(
        "/casos/{caso}/resolucion",
        summary="Resolver con un motivo",
        response_model=DetalleDelCaso,
        responses=_RESPUESTAS | {422: {"description": "El código de resolución no sirve"}},
    )
    def resolver(
        conexion: Annotated[Connection, Conexion],
        operador: Annotated[Autenticado, Operador],
        caso: Annotated[UUID, _CASO],
        cuerpo: Annotated[Resolucion, Body()],
    ) -> DetalleDelCaso:
        """Resolver un caso libre lo asigna a quien lo resolvió: una falsa alarma evidente no
        merece dos clics, y así `assigned_to` termina siendo siempre quien lo resolvió."""
        _transicion(
            conexion,
            "swq_resolver_caso(:caso, :actor, :codigo, :causa, :nota)",
            caso=caso,
            actor=operador.operator_id,
            codigo=str(cuerpo.resolution_code),
            causa=cuerpo.cause,
            nota=cuerpo.note,
        )
        return detalle_de(conexion, caso)

    @enrutador.post(
        "/casos/{caso}/cierre",
        summary="Cerrar un caso resuelto",
        response_model=DetalleDelCaso,
        responses=_RESPUESTAS,
    )
    def cerrar(
        conexion: Annotated[Connection, Conexion],
        operador: Annotated[Autenticado, Operador],
        caso: Annotated[UUID, _CASO],
        cuerpo: Annotated[SoloNota | None, Body()] = None,
    ) -> DetalleDelCaso:
        """No recibe motivo, y ahí está la regla: el motivo ya está puesto desde que se
        resolvió, y `resolved` es el único estado desde el que se llega acá."""
        _transicion(
            conexion,
            "swq_cerrar_caso(:caso, :actor, :nota)",
            caso=caso,
            actor=operador.operator_id,
            nota=cuerpo.note if cuerpo else None,
        )
        return detalle_de(conexion, caso)

    @enrutador.post(
        "/casos/{caso}/notas",
        summary="Anotar el caso sin moverlo",
        response_model=DetalleDelCaso,
        responses=_RESPUESTAS,
        status_code=201,
    )
    def anotar(
        conexion: Annotated[Connection, Conexion],
        operador: Annotated[Autenticado, Operador],
        caso: Annotated[UUID, _CASO],
        cuerpo: Annotated[Nota, Body()],
    ) -> DetalleDelCaso:
        """Se puede anotar un caso cerrado a propósito: la auditoría es append-only y una
        nota tardía es información, no una corrección."""
        _transicion(
            conexion,
            "swq_anotar_caso(:caso, :actor, :nota)",
            caso=caso,
            actor=operador.operator_id,
            nota=cuerpo.note,
        )
        return detalle_de(conexion, caso)

    return enrutador
