"""Quién es el que habla. Sale de la credencial y nunca del cuerpo (ADR 005).

Dos piezas, con dos vidas distintas:

- **La credencial** es de larga vida, se provisiona una vez en la instalación y vive en el
  Keystore del Android con respaldo de hardware. En el servidor se guarda sólo su hash de
  scrypt, porque un hash no se puede usar para hablar.

Cómo se guarda y cómo se verifica un secreto está en `shared/secretos.py` desde el ADR 034,
cuando apareció la segunda credencial —la del operador de la consola— y quedó claro que dos
implementaciones de scrypt son una que se endurece y otra que se queda. Acá queda la
política: cuánto dura el token, a quién se le emite, y qué se le contesta al que no.
- **El token** vale una hora, se pide con la credencial y es lo que viaja en cada lote. Es
  opaco y se verifica contra la base (ADR 027).

La regla que hace que todo esto sirva de algo: **`device_id` sale del token, nunca del
sobre.** El sobre lo lleva igual, y acá se compara contra el token para poder auditar a un
equipo que afirma ser otro. Es la postura del backend anterior —atribución por el sujeto
del token y no por el payload— y el hueco que cierra es el que tenía el sistema con la
llave pública de Supabase, con la que cualquiera escribía por cualquier camión.

Los tres rechazos son distintos a propósito, porque las tres respuestas del equipo son
distintas y él tiene que poder elegir sin que haya nadie en la cabina (ADR 026):

- **No mandó token, o no existe** → 401 `sin-credencial` o `credencial-invalida`. El equipo
  pide uno nuevo con su credencial y reencola el lote.
- **El token venció** → 401 `token-vencido`. Lo mismo, pero el equipo ya sabe que su
  credencial sigue buena.
- **El equipo está revocado** → 403 `equipo-revocado`. **Deja de hablar.** Reintentar es un
  equipo robado golpeando la puerta.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text

from swq_contracts import DEVICE_ID_PATTERN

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

VIDA_DEL_TOKEN = timedelta(hours=1)
"""Una hora. Corto porque un token filtrado sirve una hora, y no más corto porque un equipo
sin señal durante el cambio de token tendría que pedir otro justo cuando no puede."""


class SinCredencial(ErrorDeServicio):
    """No vino cabecera `Authorization`, o no vino como `Bearer`."""

    estado = 401
    tipo = "sin-credencial"
    titulo = "Falta la credencial"


class CredencialInvalida(ErrorDeServicio):
    """El equipo no existe, el secreto no corresponde, o el token no está en la base.

    Los tres dan el mismo error y el mismo texto a propósito: distinguir «ese equipo no
    existe» de «ese equipo existe y el secreto está mal» le dice a quien prueba cuáles de
    sus intentos vale la pena repetir.
    """

    estado = 401
    tipo = "credencial-invalida"
    titulo = "La credencial no sirve"


class TokenVencido(ErrorDeServicio):
    """Vale la pena separarlo de `credencial-invalida`: acá el equipo sabe que su
    credencial sigue buena y que basta con pedir otro token."""

    estado = 401
    tipo = "token-vencido"
    titulo = "El token venció"


class EquipoRevocado(ErrorDeServicio):
    """403 y no 401, y la diferencia importa: un 401 invita a reintentar con otra
    credencial, y acá no hay ninguna otra credencial que funcione."""

    estado = 403
    tipo = "equipo-revocado"
    titulo = "El equipo está revocado"


@dataclass(frozen=True, slots=True)
class Autenticado:
    """El equipo que habla en esta petición, según su token."""

    device_id: str


@dataclass(frozen=True, slots=True)
class TokenEmitido:
    token: str
    """En claro, y es la única vez que existe en claro del lado del servidor."""
    expires_at: datetime


# ------------------------------------------------------------------------ enrolar y emitir


def enrolar(conexion: Connection, device_id: str) -> str:
    """Le pone (o le rota) la credencial a un equipo y devuelve el secreto en claro.

    Devolverlo es el único momento en que existe: de acá en adelante en el servidor sólo
    queda el hash. Si se pierde, se vuelve a enrolar el equipo; no hay forma de recuperarlo
    y eso es lo correcto.

    Esta función no es un endpoint. El enrolamiento es un procedimiento con un operador al
    lado del equipo (ADR 005), y la ingesta —que es el servicio expuesto— no tiene permiso
    para escribir en `device_credentials`: sólo lo lee.
    """
    secreto = acunar_secreto()
    conexion.execute(
        text(
            "insert into device_credentials (device_id, secret_hash) values (:d, :h) "
            "on conflict (device_id) do update "
            "set secret_hash = excluded.secret_hash, rotated_at = now()"
        ),
        {"d": device_id, "h": cifrar(secreto)},
    )
    return secreto


def emitir(conexion: Connection, device_id: str, secreto: str) -> TokenEmitido:
    """Verifica la credencial y acuña un token de vida corta.

    `expires_at` lo calcula Postgres y no Python: el vencimiento se compara después contra
    `now()` de la base, y mezclar los dos relojes es cómo un token vive cinco minutos más o
    menos según en qué réplica se emitió.
    """
    fila = conexion.execute(
        text(
            "select c.secret_hash, d.revoked_at from devices d "
            "left join device_credentials c on c.device_id = d.device_id "
            "where d.device_id = :d"
        ),
        {"d": device_id},
    ).one_or_none()

    # Se verifica siempre, incluso contra un hash de relleno, y sólo después se mira el
    # resultado: el camino del equipo que no existe tiene que costar lo mismo que el otro.
    guardado = fila.secret_hash if fila is not None and fila.secret_hash is not None else None
    coincide = verificar(secreto, guardado if guardado is not None else HASH_DE_RELLENO)

    if fila is None or guardado is None or not coincide:
        log.warning(
            "credencial rechazada",
            extra={"device_id": device_id, "existe": fila is not None},
        )
        raise CredencialInvalida("el equipo o el secreto no corresponden")
    if fila.revoked_at is not None:
        log.warning("equipo revocado pidió token", extra={"device_id": device_id})
        raise EquipoRevocado(f"el equipo fue revocado el {fila.revoked_at.isoformat()}")

    token = acunar_token()
    vence = conexion.execute(
        text(
            "insert into device_tokens (token_hash, device_id, expires_at) "
            "values (:h, :d, now() + :vida) returning expires_at"
        ),
        {"h": huella(token), "d": device_id, "vida": VIDA_DEL_TOKEN},
    ).scalar_one()
    log.info("token emitido", extra={"device_id": device_id})
    return TokenEmitido(token=token, expires_at=vence)


# ------------------------------------------------------------------------- la dependencia

_portador = HTTPBearer(auto_error=False, description="El token corto de `POST /v1/token`")


def autenticar(
    peticion: Request,
    conexion: Annotated[Connection, Conexion],
    credencial: Annotated[HTTPAuthorizationCredentials | None, Depends(_portador)] = None,
) -> Autenticado:
    """Resuelve el equipo de esta petición, o la rechaza.

    El orden de las comprobaciones no es casual: primero la revocación y después el
    vencimiento. Un equipo revocado con el token vencido tiene que recibir «deja de
    hablar» y no «pide otro token», porque lo segundo lo manda a reintentar para siempre.
    """
    if credencial is None or not credencial.credentials:
        raise SinCredencial("se espera `Authorization: Bearer <token>`")

    fila = conexion.execute(
        text(
            "select t.device_id, d.revoked_at, t.expires_at <= now() as vencido "
            "from device_tokens t join devices d on d.device_id = t.device_id "
            "where t.token_hash = :h"
        ),
        {"h": huella(credencial.credentials)},
    ).one_or_none()

    if fila is None:
        log.warning("token desconocido", extra={"ruta": peticion.url.path})
        raise CredencialInvalida("el token no existe")
    if fila.revoked_at is not None:
        log.warning("equipo revocado con token vigente", extra={"device_id": fila.device_id})
        raise EquipoRevocado(f"el equipo fue revocado el {fila.revoked_at.isoformat()}")
    if fila.vencido:
        raise TokenVencido("pide otro token con la credencial del equipo")

    return Autenticado(device_id=fila.device_id)


Equipo = Depends(autenticar)
"""Lo que un endpoint pone para exigir un equipo autenticado."""


# -------------------------------------------------------------------------------- la ruta


class PeticionDeToken(BaseModel):
    """Lo que el equipo manda una vez por hora."""

    model_config = ConfigDict(extra="forbid")

    device_id: str = Field(pattern=DEVICE_ID_PATTERN)
    secret: str = Field(min_length=16, max_length=400)


class RespuestaDeToken(BaseModel):
    token: str
    expires_at: datetime
    token_type: Literal["Bearer"] = "Bearer"


def rutas() -> APIRouter:
    enrutador = APIRouter(tags=["identidad"])

    @enrutador.post(
        "/token",
        summary="Cambia la credencial del equipo por un token de una hora",
        response_model=RespuestaDeToken,
        responses={401: _RECHAZOS[401], 403: _RECHAZOS[403]},
    )
    def token(
        cuerpo: PeticionDeToken, conexion: Annotated[Connection, Conexion]
    ) -> RespuestaDeToken:
        emitido = emitir(conexion, cuerpo.device_id, cuerpo.secret)
        return RespuestaDeToken(token=emitido.token, expires_at=emitido.expires_at)

    return enrutador


_RECHAZOS = {
    401: {"description": "No hay credencial, no sirve, o el token venció"},
    403: {"description": "El equipo está revocado: no reintentar"},
}
