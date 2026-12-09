"""El transporte de verdad: HTTP contra `POST /v1/eventos` (ADR 027, ADR 028).

Hasta acá el simulador hablaba con un `ServidorEnMemoria` que acepta todo. Las noventa y
tres pruebas de hostilidad valen, pero prueban el equipo contra un interlocutor que nunca
dijo que no: nunca vieron un token vencido, un equipo revocado ni un lote parcialmente
rechazado. Este módulo es el que cierra ese hueco, porque hace hablar al equipo con la
ingesta real por el mismo protocolo que va a usar en el camión.

**Es `urllib` de la biblioteca estándar y no `httpx` a propósito.** `swq-simulator` no
tiene dependencias de ejecución y no las va a tener por comodidad: lo que corre acá es lo
que un Android con poco disco puede correr, y un cliente HTTP de más es una dependencia que
después hay que mantener en el aparato. Tiene además un efecto que conviene: la prueba de
extremo a extremo necesita un socket real, con lo cual prueba también la serialización, las
cabeceras y los códigos, y no un atajo en memoria.

## Las cinco respuestas y las cinco conductas

| Del servidor | Lo que hace el equipo |
|---|---|
| `200` con recibo | Borra los aceptados, borra los rechazados, reencola el silencio |
| `401` (cualquier forma) | Pide un token nuevo con su credencial y reintenta **una** vez |
| `403 equipo-revocado` | `EquipoRevocado`: deja de hablar para siempre |
| `413 lote-demasiado-largo` | `EnvioFallido`: reencola y espera. No descarta |
| `5xx`, red caída, timeout | `EnvioFallido`: reencola y espera |

El `413` es el que más tienta a hacerlo mal. El lote no va a entrar nunca con ese tamaño,
así que reintentar parece inútil y descartar parece pragmático —y sería perder datos por una
discrepancia de configuración entre el firmware y el servidor, que es exactamente el tipo de
pérdida que nadie nota hasta que hace falta el video—. Se reencola. La espera exponencial
hace que el reintento sea barato y el hueco en `seq` hace que el problema sea visible, que
es lo que se quiere: alguien tiene que bajar `tamano_lote`, y no es el equipo.
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from swq_contracts import Event

from .transporte import EnvioFallido, EquipoRevocado, Rechazo, Recibo

log = logging.getLogger(__name__)

TIEMPO_LIMITE_S = 10.0
"""Lo que espera por una respuesta. Corto: un lote que tarda más que esto en una red mala
conviene reintentarlo que esperarlo, porque mientras espera no emite ni guarda."""

MARGEN_DE_RENOVACION = timedelta(minutes=1)
"""Cuánto antes del vencimiento pide uno nuevo. Sin margen, un token que vence durante el
viaje de ida da un `401` evitable por cada cambio de hora."""

PREFIJO_DE_TIPO = "urn:swq:error:"
"""El mismo del ADR 026. Acá se quita para que el equipo compare contra `seq-repetida` y no
contra la URN entera, que es presentación."""

_JSON = "application/json"


class TransporteHTTP:
    """El equipo del otro lado del cable. Guarda la credencial y administra su token.

    La credencial de larga vida vive en esta instancia como vive en el Keystore del Android:
    el equipo la usa para pedir tokens y nunca la manda en un lote. El token se pide cuando
    no hay, cuando está por vencer, y cuando el servidor dice que no sirve —esos tres casos
    son uno solo desde acá, y es la razón por la que `_asegurar_token` existe.
    """

    def __init__(
        self,
        base_url: str,
        device_id: str,
        secreto: str,
        *,
        tiempo_limite_s: float = TIEMPO_LIMITE_S,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.device_id = device_id
        self._secreto = secreto
        self.tiempo_limite_s = tiempo_limite_s

        self._token: str | None = None
        self._vence: datetime | None = None

        self.tokens_pedidos = 0
        """Cuántas veces cambió la credencial por un token. Una por hora es lo esperado; que
        suba más rápido significa que algo está invalidando tokens y vale saberlo."""
        self.renovaciones_por_401 = 0
        """Las veces que el servidor rechazó un token que el equipo creía bueno. Son las que
        el margen de renovación no alcanzó a prevenir."""

    # ------------------------------------------------------------------------ el contrato

    def enviar(self, lote: tuple[Event, ...]) -> Recibo:
        """Entrega el lote y devuelve el recibo. La única puerta que usa el equipo."""
        cuerpo = json.dumps([evento.model_dump(mode="json") for evento in lote]).encode()
        estado, respuesta = self._lote(cuerpo, self._asegurar_token())

        if estado == 401:
            # El token no servía aunque no hubiera vencido todavía según el reloj del equipo:
            # pudo ser una revocación, un reinicio del servidor o un desvío de hora. Se pide
            # uno nuevo y se reintenta **una** vez. Dos veces sería un lazo cerrado contra un
            # servidor que siempre dice 401, y el que tiene que esperar es el equipo.
            self.renovaciones_por_401 += 1
            self._olvidar_token()
            estado, respuesta = self._lote(cuerpo, self._asegurar_token())

        if estado == 403:
            raise EquipoRevocado(self._detalle(respuesta, "el servidor revocó este equipo"))
        if estado != 200:
            raise EnvioFallido(f"{estado}: {self._detalle(respuesta, 'sin detalle')}")
        return _recibo(respuesta)

    # -------------------------------------------------------------------------- el token

    def _asegurar_token(self) -> str:
        """El token vigente, pidiendo uno si no hay o si está por vencer."""
        vigente = self._vence is not None and datetime.now(UTC) + MARGEN_DE_RENOVACION < (
            self._vence
        )
        if self._token is not None and vigente:
            return self._token
        return self._pedir_token()

    def _pedir_token(self) -> str:
        estado, respuesta = self._pedir(
            "/v1/token",
            json.dumps({"device_id": self.device_id, "secret": self._secreto}).encode(),
            cabeceras={},
        )
        if estado == 403:
            raise EquipoRevocado(self._detalle(respuesta, "el servidor revocó este equipo"))
        if estado != 200:
            # Un `401` acá es distinto de un `401` por el token: la credencial de larga vida
            # no sirve, y eso no se arregla pidiendo otra cosa. Igual se reintenta, porque la
            # alternativa —darse de baja solo— convierte un error de provisión en pérdida de
            # datos. Lo que lo hace visible es el contador y el log.
            log.warning("no se pudo pedir token", extra={"estado": estado})
            raise EnvioFallido(f"token {estado}: {self._detalle(respuesta, 'sin detalle')}")

        emitido = json.loads(respuesta)
        self._token = str(emitido["token"])
        self._vence = datetime.fromisoformat(str(emitido["expires_at"]))
        self.tokens_pedidos += 1
        return self._token

    def _olvidar_token(self) -> None:
        self._token = None
        self._vence = None

    # --------------------------------------------------------------------------- el cable

    def _lote(self, cuerpo: bytes, token: str) -> tuple[int, bytes]:
        return self._pedir("/v1/eventos", cuerpo, cabeceras={"Authorization": f"Bearer {token}"})

    def _pedir(self, ruta: str, cuerpo: bytes, *, cabeceras: dict[str, str]) -> tuple[int, bytes]:
        """Un POST. Devuelve estado y cuerpo; convierte la red caída en `EnvioFallido`.

        Los `4xx` y `5xx` **no** son excepciones acá y sí lo son en `urllib`: quien decide
        qué hacer con un código es el que conoce el contrato, y es `enviar`. Un `HTTPError`
        trae el cuerpo, que es donde viene el `problem+json` con el motivo.
        """
        peticion = urllib.request.Request(
            f"{self.base_url}{ruta}",
            data=cuerpo,
            headers={"Content-Type": _JSON, "Accept": _JSON, **cabeceras},
            method="POST",
        )
        try:
            with urllib.request.urlopen(peticion, timeout=self.tiempo_limite_s) as respuesta:
                return int(respuesta.status), bytes(respuesta.read())
        except urllib.error.HTTPError as error:
            return int(error.code), bytes(error.read())
        except (urllib.error.URLError, OSError) as error:
            # `URLError` es DNS, conexión rechazada y timeout; `OSError` es el resto de la
            # pila. Todo eso es "no se entregó", que es un reintento y no un rechazo.
            raise EnvioFallido(f"no se pudo entregar: {error}") from error

    @staticmethod
    def _detalle(respuesta: bytes, por_omision: str) -> str:
        """El `detail` del `problem+json`, o algo decible. Nunca levanta: esto corre en el
        camino de un error y un error al explicar un error esconde el original."""
        try:
            problema = json.loads(respuesta)
        except (json.JSONDecodeError, UnicodeDecodeError):
            return por_omision
        if not isinstance(problema, dict):
            return por_omision
        return str(problema.get("detail") or problema.get("title") or por_omision)


def _recibo(respuesta: bytes) -> Recibo:
    """El recibo del servidor en el del equipo. Lo que no se entiende, se reencola.

    Un id que no es un UUID o un recibo que no tiene las llaves esperadas no se inventa: lo
    que no aparece en ninguna lista vuelve a la cola y se reintenta, que es el final seguro.
    Lo caro sería lo contrario —tomar por aceptado algo que no lo está— y por eso el parseo
    es estricto para aceptar y laxo para rechazar.
    """
    try:
        crudo = json.loads(respuesta)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise EnvioFallido(f"el recibo no es JSON: {error}") from error
    if not isinstance(crudo, dict):
        raise EnvioFallido("el recibo no es un objeto")

    aceptados = tuple(
        identificador
        for crudo_id in crudo.get("accepted", [])
        if (identificador := _uuid(crudo_id)) is not None
    )
    rechazados = tuple(_rechazo(uno) for uno in crudo.get("rejected", []) if isinstance(uno, dict))
    return Recibo(aceptados=aceptados, rechazados=rechazados)


def _rechazo(crudo: dict[str, Any]) -> Rechazo:
    tipo = str(crudo.get("type", ""))
    return Rechazo(
        event_id=_uuid(crudo.get("event_id")),
        tipo=tipo.removeprefix(PREFIJO_DE_TIPO),
        detalle=str(crudo.get("detail", "")),
    )


def _uuid(valor: object) -> UUID | None:
    if not isinstance(valor, str):
        return None
    try:
        return UUID(valor)
    except ValueError:
        return None
