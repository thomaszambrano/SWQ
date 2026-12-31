"""Quién está mirando la consola. Es la puerta que el ADR 033 dijo que faltaba.

La forma es la misma de `ingest_api/identidad.py` y por la misma razón (ADR 027): una
credencial de larga vida que no viaja en cada petición, y un token opaco que sí, verificado
contra la base. La criptografía está en `shared/secretos.py`, que es de los dos. Lo que
cambia es la política, porque del otro lado hay una persona y no un camión:

- **La sesión dura un turno, no una hora.** Un equipo sin nadie en la cabina pide otro token
  solo y nadie se entera. Una operadora a la que la sesión se le vence a las tres de la
  mañana tiene que volver a escribir la contraseña mientras mira una cola de casos críticos,
  y eso es cómo se aprende a dejar la sesión abierta en una máquina compartida.
- **Se puede cerrar.** `DELETE /v1/sesion` revoca sólo esa sesión. Un equipo no cierra
  sesión; una persona que termina su turno en un computador compartido, sí.
- **La credencial se bloquea.** Contra 256 bits aleatorios no hay diccionario que probar;
  contra una contraseña que eligió alguien, sí. scrypt encarece cada intento, pero no
  detiene a quien tiene tiempo: lo que lo detiene es que después de diez intentos fallidos
  la credencial no sirva durante quince minutos, aunque la contraseña sea la correcta.

Lo que acá **no** hay es autorización. Un operador autenticado puede ver y atender todo lo
que la consola ve y atiende. «Autenticado» no es «autorizado para ver esta flota» (ADR 033)
y el día que haya una segunda flota esa es una decisión con su propio ADR; mientras tanto no
hay una columna de rol que nadie consulta, porque una columna así da la sensación de que la
pregunta está contestada.

Dar de alta a un operador **no es un endpoint**. Es un procedimiento con un administrador,
igual que enrolar un equipo (ADR 005), y la consola no tiene `insert` sobre `operators`:
sólo lo lee.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text

from ..shared import Conexion, ErrorDeServicio
from ..shared.secretos import (
    HASH_DE_RELLENO,
    acunar_secreto,
    acunar_token,
    cifrar,
    huella,
    verificar,
)

log = logging.getLogger(__name__)

VIDA_DE_LA_SESION = timedelta(hours=12)
"""Un turno. Más corto obliga a volver a entrar en mitad de la noche con la cola llena, que
es exactamente la situación en la que nadie quiere escribir una contraseña; más largo
convierte una máquina compartida en una sesión permanente."""

INTENTOS_ANTES_DEL_BLOQUEO = 10
"""Diez. Suficiente para equivocarse con el teclado en inglés, con mayúsculas puestas y con
la contraseña del sistema anterior, y muy poco para un diccionario."""

DURACION_DEL_BLOQUEO = timedelta(minutes=15)
"""Se libera solo. A las tres de la mañana no hay administrador que lo desbloquee, y un
bloqueo que sólo un administrador levanta es el atacante consiguiendo lo que buscaba. El
precio está medido: quien conozca un `operator_id` puede dejar a esa persona quince minutos
afuera, y eso es más barato que dejarlo adivinar sin límite."""

LARGO_MINIMO = 12
"""De una contraseña nueva. No hay reglas de mayúsculas y símbolos a propósito: producen
`Flota2026!` y no entropía."""


class SinSesion(ErrorDeServicio):
    """No vino cabecera `Authorization`, o no vino como `Bearer`."""

    estado = 401
    tipo = "sin-sesion"
    titulo = "Falta la sesión"


class CredencialInvalida(ErrorDeServicio):
    """El operador no existe, no tiene contraseña, la contraseña no corresponde, o la sesión
    no está en la base.

    Los cuatro dan el mismo error y el mismo texto, por lo mismo que en la ingesta:
    distinguir «esa persona no trabaja acá» de «esa persona trabaja acá y la contraseña está
    mal» le dice a quien prueba cuáles de sus intentos vale la pena repetir, y además revela
    la nómina.
    """

    estado = 401
    tipo = "credencial-invalida"
    titulo = "La credencial no sirve"


class SesionVencida(ErrorDeServicio):
    """Separado de `credencial-invalida` porque la consola tiene que poder distinguir entre
    mandar a alguien a la pantalla de entrada y decirle «se venció tu turno, vuelve a
    entrar»."""

    estado = 401
    tipo = "sesion-vencida"
    titulo = "La sesión venció"


class OperadorBloqueado(ErrorDeServicio):
    """429 y no 401: el problema no es la credencial, es la cantidad de intentos.

    Que diga la verdad —«está bloqueada hasta tal hora»— es una decisión. Callarlo sólo
    confundiría a la persona legítima, que tiene la contraseña correcta y no entiende por qué
    no entra; y para saberlo hay que haber fallado diez veces, así que no es una forma barata
    de enumerar a nadie.
    """

    estado = 429
    tipo = "operador-bloqueado"
    titulo = "Demasiados intentos"


class OperadorRevocado(ErrorDeServicio):
    """403 y no 401, igual que con un equipo revocado: un 401 invita a reintentar con otra
    credencial, y acá no hay ninguna otra credencial que funcione."""

    estado = 403
    tipo = "operador-revocado"
    titulo = "El operador está revocado"


@dataclass(frozen=True, slots=True)
class Autenticado:
    """Quién hace esta petición, según su sesión. Es lo que queda escrito en la auditoría de
    cada caso que toque, y por eso sale del token y nunca del cuerpo."""

    operator_id: str
    name: str


@dataclass(frozen=True, slots=True)
class SesionAbierta:
    token: str
    """En claro, y es la única vez que existe en claro del lado del servidor."""
    expires_at: datetime
    operator_id: str
    name: str


# ------------------------------------------------------------------- alta y cambio de clave


def dar_de_alta(
    conexion: Connection,
    operator_id: str,
    nombre: str,
    *,
    email: str | None = None,
    secreto: str | None = None,
) -> str:
    """Crea el operador si no existe, le pone (o le rota) la contraseña, y la devuelve.

    Devolverla es el único momento en que existe: de acá en adelante en el servidor sólo
    queda el hash de scrypt. Sin `secreto` acuña uno aleatorio, que es lo que hay que hacer
    cuando el alta la corre un administrador y la persona la cambia después.

    No es un endpoint, y no lo es por la misma razón que `enrolar` no lo es: la consola —que
    es el servicio expuesto— no tiene `insert` sobre `operators`. Esto corre con el rol
    dueño del esquema, con un administrador al lado.
    """
    clave = secreto if secreto is not None else acunar_secreto()
    if len(clave) < LARGO_MINIMO:
        raise ValueError(f"la contraseña tiene que tener al menos {LARGO_MINIMO} caracteres")
    conexion.execute(
        text(
            "insert into operators (operator_id, name, email) values (:o, :n, :e) "
            "on conflict (operator_id) do update set name = excluded.name, email = excluded.email"
        ),
        {"o": operator_id, "n": nombre, "e": email},
    )
    conexion.execute(
        text(
            "insert into operator_credentials (operator_id, secret_hash) values (:o, :h) "
            "on conflict (operator_id) do update "
            "set secret_hash = excluded.secret_hash, rotated_at = now(), "
            "    failed_attempts = 0, locked_until = null"
        ),
        {"o": operator_id, "h": cifrar(clave)},
    )
    return clave


# --------------------------------------------------------------------- abrir y cerrar sesión


def abrir_sesion(conexion: Connection, operator_id: str, secreto: str) -> SesionAbierta:
    """Verifica la contraseña y acuña una sesión.

    El orden de las comprobaciones es el que importa acá, y no es el mismo que en la
    ingesta. El bloqueo se mira **antes** que la contraseña, porque si se mirara después, la
    contraseña correcta de una credencial bloqueada abriría sesión y el bloqueo no sería
    ninguno. Y mientras está bloqueada no se cuentan más intentos: contarlos dejaría que
    quien provocó el bloqueo lo extienda para siempre sin saber nunca una sola contraseña.

    `expires_at` y el bloqueo los calcula Postgres y no Python, por lo mismo que en la
    ingesta: se comparan después contra el `now()` de la base, y mezclar los dos relojes es
    cómo una sesión vive diez minutos de más según en qué réplica se emitió.
    """
    fila = conexion.execute(
        text(
            "select o.name, o.revoked_at, c.secret_hash, c.failed_attempts, "
            "       (c.locked_until is not null and c.locked_until > now()) as bloqueado, "
            "       c.locked_until "
            "  from operators o "
            "  left join operator_credentials c on c.operator_id = o.operator_id "
            " where o.operator_id = :o"
        ),
        {"o": operator_id},
    ).one_or_none()

    # Se verifica siempre, incluso contra un hash de relleno, y sólo después se mira el
    # resultado: el camino del operador que no existe tiene que costar lo mismo que el otro.
    guardado = fila.secret_hash if fila is not None and fila.secret_hash is not None else None
    coincide = verificar(secreto, guardado if guardado is not None else HASH_DE_RELLENO)

    if fila is not None and fila.bloqueado:
        log.warning("intento sobre credencial bloqueada", extra={"operator_id": operator_id})
        raise OperadorBloqueado(
            f"demasiados intentos fallidos: la credencial no sirve hasta las "
            f"{fila.locked_until.isoformat()}"
        )

    if fila is None or guardado is None or not coincide:
        _contar_el_fallo(conexion, operator_id, fila.failed_attempts if fila is not None else None)
        log.warning(
            "credencial de operador rechazada",
            extra={"operator_id": operator_id, "existe": fila is not None},
        )
        raise CredencialInvalida("el operador o la contraseña no corresponden")

    if fila.revoked_at is not None:
        log.warning("operador revocado intentó entrar", extra={"operator_id": operator_id})
        raise OperadorRevocado(f"el operador fue revocado el {fila.revoked_at.isoformat()}")

    conexion.execute(
        text(
            "update operator_credentials set failed_attempts = 0, locked_until = null "
            "where operator_id = :o"
        ),
        {"o": operator_id},
    )
    token = acunar_token()
    vence = conexion.execute(
        text(
            "insert into operator_sessions (token_hash, operator_id, expires_at) "
            "values (:h, :o, now() + :vida) returning expires_at"
        ),
        {"h": huella(token), "o": operator_id, "vida": VIDA_DE_LA_SESION},
    ).scalar_one()
    log.info("sesión abierta", extra={"operator_id": operator_id})
    return SesionAbierta(token=token, expires_at=vence, operator_id=operator_id, name=fila.name)


def _contar_el_fallo(conexion: Connection, operator_id: str, fallos: int | None) -> None:
    """Suma uno, y bloquea al llegar al décimo. Si el operador no existe no hay nada que
    contar: no hay fila donde escribirlo, y crearla sería dejar que cualquiera llene la
    tabla de credenciales con nombres inventados.

    Va en una conexión aparte, con su propio `commit`, y esa es la única parte de este
    módulo que rompe la regla de «una transacción por petición». Tiene que ser así: la
    petición termina en un 401, el 401 hace `rollback`, y un contador de intentos que se
    deshace junto con el intento no cuenta nada. Es el mismo motor y es una sola fila, así
    que no hay nada que se pueda quedar colgado: la transacción de la petición sólo leyó
    esta tabla, sin bloquearla.
    """
    if fallos is None:
        return
    with conexion.engine.begin() as aparte:
        aparte.execute(
            text(
                "update operator_credentials "
                "   set failed_attempts = failed_attempts + 1, "
                "       locked_until = case when failed_attempts + 1 >= :tope "
                "                           then now() + :castigo else locked_until end "
                " where operator_id = :o"
            ),
            {
                "o": operator_id,
                "tope": INTENTOS_ANTES_DEL_BLOQUEO,
                "castigo": DURACION_DEL_BLOQUEO,
            },
        )


def cerrar_sesion(conexion: Connection, token: str) -> None:
    """Revoca esa sesión y ninguna otra.

    No falla si el token no existe o si ya estaba cerrada: cerrar sesión dos veces, o cerrar
    una que venció, es exactamente el mismo resultado —esa sesión no sirve— y contestar un
    error le daría a quien prueba tokens una forma de saber cuáles existen.
    """
    conexion.execute(
        text(
            "update operator_sessions set revoked_at = now() "
            "where token_hash = :h and revoked_at is null"
        ),
        {"h": huella(token)},
    )


# -------------------------------------------------------------------------- la dependencia

_portador = HTTPBearer(auto_error=False, description="El token de `POST /v1/sesion`")


def autenticar(
    peticion: Request,
    conexion: Annotated[Connection, Conexion],
    credencial: Annotated[HTTPAuthorizationCredentials | None, Depends(_portador)] = None,
) -> Autenticado:
    """Resuelve el operador de esta petición, o la rechaza.

    Primero la revocación y después el vencimiento, igual que con un equipo: a alguien a
    quien echaron hay que decirle «deja de hablar» y no «vuelve a entrar», porque lo segundo
    lo manda a probar la contraseña para siempre.
    """
    if credencial is None or not credencial.credentials:
        raise SinSesion("se espera `Authorization: Bearer <token>`")

    fila = conexion.execute(
        text(
            "select s.operator_id, o.name, o.revoked_at, s.revoked_at as cerrada, "
            "       s.expires_at <= now() as vencida "
            "  from operator_sessions s join operators o on o.operator_id = s.operator_id "
            " where s.token_hash = :h"
        ),
        {"h": huella(credencial.credentials)},
    ).one_or_none()

    if fila is None or fila.cerrada is not None:
        log.warning("sesión desconocida o cerrada", extra={"ruta": peticion.url.path})
        raise CredencialInvalida("la sesión no existe")
    if fila.revoked_at is not None:
        log.warning("operador revocado con sesión vigente", extra={"operator_id": fila.operator_id})
        raise OperadorRevocado(f"el operador fue revocado el {fila.revoked_at.isoformat()}")
    if fila.vencida:
        raise SesionVencida("vuelve a entrar con tu contraseña")

    return Autenticado(operator_id=fila.operator_id, name=fila.name)


Operador = Depends(autenticar)
"""Lo que un endpoint pone para exigir un operador autenticado. Está en **todos** los
endpoints de la consola, y el día que alguien escriba uno sin esto, la prueba que recorre
las rutas de la aplicación y exige la dependencia es la que lo encuentra."""


# ------------------------------------------------------------------------------- las rutas


class PeticionDeSesion(BaseModel):
    """Lo que la consola manda una vez por turno."""

    model_config = ConfigDict(extra="forbid")

    operator_id: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=400)
    """Sin mínimo real acá a propósito: el mínimo se exige al poner la contraseña, no al
    escribirla. Exigir doce caracteres para intentar entrar le diría a quien prueba que
    ninguna contraseña de la base tiene menos."""


class RespuestaDeSesion(BaseModel):
    token: str
    expires_at: datetime
    operator_id: str
    name: str
    token_type: Literal["Bearer"] = "Bearer"


def rutas() -> APIRouter:
    enrutador = APIRouter(tags=["identidad"])

    @enrutador.post(
        "/sesion",
        summary="Cambia la contraseña del operador por una sesión de doce horas",
        response_model=RespuestaDeSesion,
        responses={401: _RECHAZOS[401], 403: _RECHAZOS[403], 429: _RECHAZOS[429]},
    )
    def entrar(
        cuerpo: PeticionDeSesion, conexion: Annotated[Connection, Conexion]
    ) -> RespuestaDeSesion:
        abierta = abrir_sesion(conexion, cuerpo.operator_id, cuerpo.password)
        return RespuestaDeSesion(
            token=abierta.token,
            expires_at=abierta.expires_at,
            operator_id=abierta.operator_id,
            name=abierta.name,
        )

    @enrutador.delete(
        "/sesion",
        summary="Cierra esta sesión",
        status_code=status.HTTP_204_NO_CONTENT,
        responses={401: _RECHAZOS[401]},
    )
    def salir(
        conexion: Annotated[Connection, Conexion],
        credencial: Annotated[HTTPAuthorizationCredentials | None, Depends(_portador)] = None,
    ) -> Response:
        if credencial is None or not credencial.credentials:
            raise SinSesion("se espera `Authorization: Bearer <token>`")
        cerrar_sesion(conexion, credencial.credentials)
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return enrutador


_RECHAZOS = {
    401: {"description": "No hay sesión, no sirve, o venció"},
    403: {"description": "El operador está revocado: no reintentar"},
    429: {"description": "Demasiados intentos fallidos: la credencial está bloqueada"},
}
