"""Cómo se guarda y se verifica un secreto. Lo mismo para un equipo y para una persona.

Estaba en `ingest_api/identidad.py`, donde nació con la credencial del equipo, y se mudó
acá cuando apareció la segunda credencial: la del operador de la consola (ADR 034). Las dos
guardan un hash de scrypt con los parámetros adentro y buscan un token por su SHA-256, y
dos implementaciones de eso es una que se endurece y otra que se queda. Es exactamente el
tipo de cosa que `shared/` existe para que no pase.

Lo que **no** vive acá es ninguna política: cuánto dura un token, cuántos intentos se
toleran, a quién se le emite. Eso es distinto para un camión y para una persona, y cada
servicio lo decide en su módulo de identidad. Acá sólo está la criptografía.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import re
import secrets

log = logging.getLogger(__name__)

BYTES_DE_ENTROPIA = 32
"""256 bits, tanto para un secreto acuñado acá como para un token. No hay diccionario que
probar contra esto, y es la razón por la que un token se guarda con SHA-256 y no con
scrypt. Para una contraseña que eligió una persona no vale lo mismo, y por eso la
contraseña se guarda con scrypt igual que un secreto largo."""

_COSTO = (2**14, 8, 1)
"""`n`, `r`, `p` de scrypt. 16 MiB y unas decenas de milisegundos: se paga al verificar una
credencial de larga vida —una vez por hora y por equipo, una vez por turno y por persona—,
nunca en una petición que lleva token."""

_FORMA_DEL_HASH = re.compile(r"^scrypt\$(\d+)\$(\d+)\$(\d+)\$([A-Za-z0-9+/=]+)\$([A-Za-z0-9+/=]+)$")

HASH_DE_RELLENO = "scrypt$16384$8$1$cmVsbGVubw==$cmVsbGVubw=="
"""Un hash que no corresponde a ningún secreto, para verificar contra él cuando el sujeto no
existe. Sin esto, un identificador inexistente contesta en microsegundos y uno real en
decenas de milisegundos, y esa diferencia es un oráculo que enumera la flota —o el
personal—."""


def acunar_secreto() -> str:
    """Un secreto nuevo, en claro. Se devuelve una vez y no se vuelve a poder leer."""
    return secrets.token_urlsafe(BYTES_DE_ENTROPIA)


def cifrar(secreto: str) -> str:
    """`scrypt$n$r$p$sal$digest`, con los parámetros adentro.

    Van adentro y no en una constante porque el día que haya que endurecer scrypt, las
    credenciales viejas tienen que seguir verificándose con los parámetros con que se
    crearon. Con el costo en una constante, subirlo saca de línea a todo el mundo hasta que
    cada uno rote su credencial.
    """
    n, r, p = _COSTO
    sal = secrets.token_bytes(16)
    digest = hashlib.scrypt(secreto.encode(), salt=sal, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${_b64(sal)}${_b64(digest)}"


def verificar(secreto: str, guardado: str) -> bool:
    """Cierto si el secreto produce el hash guardado, en tiempo constante."""
    if (partes := _FORMA_DEL_HASH.match(guardado)) is None:
        log.error("hash de credencial con forma desconocida")
        return False
    n, r, p = (int(partes[i]) for i in (1, 2, 3))
    sal, esperado = base64.b64decode(partes[4]), base64.b64decode(partes[5])
    calculado = hashlib.scrypt(secreto.encode(), salt=sal, n=n, r=r, p=p, dklen=len(esperado) or 32)
    return hmac.compare_digest(calculado, esperado)


def _b64(crudo: bytes) -> str:
    return base64.b64encode(crudo).decode()


def huella(token: str) -> str:
    """El hash con el que se busca un token en la base. SHA-256 en hexadecimal."""
    return hashlib.sha256(token.encode()).hexdigest()


def acunar_token() -> str:
    """Un token opaco de 256 bits. Lo que viaja en `Authorization: Bearer`."""
    return secrets.token_urlsafe(BYTES_DE_ENTROPIA)
