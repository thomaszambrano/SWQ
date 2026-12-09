"""El cliente HTTP: el token, los cinco códigos y el recibo.

Las respuestas están guionadas y el servidor es de verdad: `http.server` en un hilo, un
puerto que el sistema elige y `urllib` hablando por un socket. Un doble que reemplazara
`_pedir` probaría el `if` y no el cliente, y justamente lo que acá puede estar mal es lo que
vive en el borde —la cabecera, el `HTTPError` que trae el cuerpo, el `413` que `urllib`
levanta como excepción— y no la rama del `if`.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Any
from uuid import uuid4

import pytest
from banco import CIERRE, EQUIPO, cierre, latido

from swq_simulator import (
    EnvioFallido,
    Equipo,
    EquipoRevocado,
    Outbox,
    TransporteHTTP,
    reloj_de,
)

SECRETO = "un-secreto-de-mas-de-dieciseis-caracteres"
TOKEN = "tok_de_prueba"


# ----------------------------------------------------------------- el servidor guionado


def _vence(en: timedelta = timedelta(hours=1)) -> str:
    return (datetime.now(UTC) + en).isoformat()


@dataclass
class Respuesta:
    """Lo que el servidor va a contestar. `cuerpo` se serializa si no es `bytes`."""

    estado: int = 200
    cuerpo: Any = field(default_factory=dict)

    def bytes_(self) -> bytes:
        if isinstance(self.cuerpo, bytes):
            return self.cuerpo
        return json.dumps(self.cuerpo).encode()


def token_ok(token: str = TOKEN, en: timedelta = timedelta(hours=1)) -> Respuesta:
    return Respuesta(200, {"token": token, "expires_at": _vence(en), "token_type": "Bearer"})


def recibo(
    aceptados: tuple[str, ...] = (), rechazados: tuple[dict[str, Any], ...] = ()
) -> Respuesta:
    return Respuesta(
        200,
        {
            "accepted": list(aceptados),
            "rejected": list(rechazados),
            "stored": len(aceptados),
            "unknown": 0,
        },
    )


def problema(estado: int, tipo: str, detalle: str) -> Respuesta:
    return Respuesta(
        estado,
        {
            "type": f"urn:swq:error:{tipo}",
            "title": tipo,
            "status": estado,
            "detail": detalle,
        },
    )


@dataclass
class Entrega:
    """Una petición como la vio el servidor."""

    ruta: str
    autorizacion: str | None
    cuerpo: Any


class Guion:
    """Las respuestas por ruta, en orden. La última se repite si se agota.

    Que se repita no es pereza: hace que una prueba que escribe dos respuestas diga «y
    después siempre esto», que es lo que casi siempre quiere decir.
    """

    def __init__(self, **por_ruta: list[Respuesta]) -> None:
        self.por_ruta = {f"/v1/{nombre}": lista for nombre, lista in por_ruta.items()}
        self.entregas: list[Entrega] = []

    def siguiente(self, ruta: str) -> Respuesta:
        lista = self.por_ruta.get(ruta)
        if not lista:
            return Respuesta(404, {"detail": f"el guion no dice nada de {ruta}"})
        return lista.pop(0) if len(lista) > 1 else lista[0]

    def rutas(self, nombre: str) -> list[Entrega]:
        return [entrega for entrega in self.entregas if entrega.ruta == f"/v1/{nombre}"]


def _manejador(guion: Guion) -> type[BaseHTTPRequestHandler]:
    class Manejador(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.0"

        def do_POST(self) -> None:
            largo = int(self.headers.get("Content-Length", "0"))
            crudo = self.rfile.read(largo)
            try:
                cuerpo = json.loads(crudo) if crudo else None
            except json.JSONDecodeError:
                cuerpo = crudo
            guion.entregas.append(Entrega(self.path, self.headers.get("Authorization"), cuerpo))
            respuesta = guion.siguiente(self.path)
            datos = respuesta.bytes_()
            self.send_response(respuesta.estado)
            self.send_header("Content-Type", "application/problem+json")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        def log_message(self, formato: str, *args: Any) -> None:
            """Sin esto, cada petición de cada prueba va a stderr."""

    return Manejador


@dataclass
class Falso:
    """El servidor levantado, con su guion y su URL."""

    url: str
    guion: Guion


@contextmanager
def levantar(guion: Guion) -> Iterator[Falso]:
    """El servidor en un hilo, en un puerto que elige el sistema.

    El puerto lo elige el sistema (`0`) y no la prueba: un puerto fijo hace que dos corridas
    en paralelo, o una corrida después de otra que no cerró a tiempo, fallen por una razón
    que no tiene nada que ver con lo que se está probando.
    """
    servidor = ThreadingHTTPServer(("127.0.0.1", 0), _manejador(guion))
    hilo = Thread(target=servidor.serve_forever, daemon=True)
    hilo.start()
    try:
        yield Falso(f"http://127.0.0.1:{servidor.server_port}", guion)
    finally:
        servidor.shutdown()
        servidor.server_close()
        hilo.join(timeout=2)


def transporte_de(falso: Falso) -> TransporteHTTP:
    return TransporteHTTP(falso.url, EQUIPO, SECRETO, tiempo_limite_s=2.0)


# ------------------------------------------------------------------------------- el token


def test_pide_el_token_una_vez_y_lo_reusa() -> None:
    """La credencial se cambia por un token una vez por hora, no una vez por lote."""
    guion = Guion(token=[token_ok()], eventos=[recibo()])
    with levantar(guion) as falso:
        transporte = transporte_de(falso)
        transporte.enviar((cierre(0),))
        transporte.enviar((latido(1),))

        assert transporte.tokens_pedidos == 1
        assert len(guion.rutas("token")) == 1
        assert [entrega.autorizacion for entrega in guion.rutas("eventos")] == [
            f"Bearer {TOKEN}"
        ] * 2


def test_la_credencial_de_larga_vida_no_viaja_en_el_lote() -> None:
    """Lo que hace que un token filtrado valga una hora y no para siempre (ADR 027)."""
    guion = Guion(token=[token_ok()], eventos=[recibo()])
    with levantar(guion) as falso:
        transporte_de(falso).enviar((cierre(0),))

        del guion.entregas[0]  # la petición del token, que sí lo lleva
        assert SECRETO not in json.dumps([entrega.cuerpo for entrega in guion.entregas])


def test_un_token_por_vencer_se_renueva_antes_de_usarlo() -> None:
    """El margen existe para que el cambio de hora no cueste un `401` por equipo."""
    guion = Guion(
        token=[token_ok(en=timedelta(seconds=30)), token_ok("tok_nuevo")],
        eventos=[recibo()],
    )
    with levantar(guion) as falso:
        transporte = transporte_de(falso)
        transporte.enviar((cierre(0),))
        transporte.enviar((latido(1),))

        assert transporte.tokens_pedidos == 2
        assert transporte.renovaciones_por_401 == 0
        assert guion.rutas("eventos")[1].autorizacion == "Bearer tok_nuevo"


def test_el_lote_lleva_el_sobre_entero() -> None:
    """Lo que viaja es el contrato, no una forma propia del simulador."""
    guion = Guion(token=[token_ok()], eventos=[recibo()])
    with levantar(guion) as falso:
        evento = cierre(0)
        transporte_de(falso).enviar((evento,))

        enviado = guion.rutas("eventos")[0].cuerpo
        assert isinstance(enviado, list)
        assert enviado == [json.loads(evento.model_dump_json())]


# ------------------------------------------------------------------------- los rechazos


def test_un_401_renueva_el_token_y_reintenta_una_vez() -> None:
    guion = Guion(
        token=[token_ok(), token_ok("tok_nuevo")],
        eventos=[problema(401, "token-vencido", "el token venció"), recibo()],
    )
    with levantar(guion) as falso:
        transporte = transporte_de(falso)
        transporte.enviar((cierre(0),))

        assert transporte.renovaciones_por_401 == 1
        assert transporte.tokens_pedidos == 2
        assert [e.autorizacion for e in guion.rutas("eventos")] == [
            f"Bearer {TOKEN}",
            "Bearer tok_nuevo",
        ]


def test_dos_401_seguidos_fallan_y_no_entran_en_un_lazo() -> None:
    """Un servidor que siempre dice 401 no puede hacer que el equipo lo golpee sin parar:
    el que tiene que esperar es el equipo, y la espera la pone el outbox."""
    guion = Guion(token=[token_ok()], eventos=[problema(401, "credencial-invalida", "no sirve")])
    with levantar(guion) as falso:
        with pytest.raises(EnvioFallido):
            transporte_de(falso).enviar((cierre(0),))

        assert len(guion.rutas("eventos")) == 2


def test_un_403_en_el_lote_es_el_equipo_revocado() -> None:
    guion = Guion(
        token=[token_ok()], eventos=[problema(403, "equipo-revocado", "ya no es de la flota")]
    )
    with levantar(guion) as falso, pytest.raises(EquipoRevocado, match="ya no es de la flota"):
        transporte_de(falso).enviar((cierre(0),))


def test_un_403_al_pedir_el_token_tambien_es_revocacion() -> None:
    """Un equipo revocado no consigue tokens. Si esto fuera `EnvioFallido`, un aparato
    robado golpearía la puerta del token para siempre con espera exponencial."""
    guion = Guion(token=[problema(403, "equipo-revocado", "ya no es de la flota")])
    with levantar(guion) as falso, pytest.raises(EquipoRevocado):
        transporte_de(falso).enviar((cierre(0),))


def test_un_lote_demasiado_largo_falla_pero_no_se_descarta() -> None:
    """No va a entrar nunca con ese tamaño, y aun así se reencola: perder datos por una
    discrepancia de configuración es peor que reintentar en vano con espera."""
    guion = Guion(token=[token_ok()], eventos=[problema(413, "lote-demasiado-largo", "demasiados")])
    with levantar(guion) as falso, pytest.raises(EnvioFallido, match="413"):
        transporte_de(falso).enviar((cierre(0),))


def test_un_500_es_un_envio_fallido() -> None:
    guion = Guion(token=[token_ok()], eventos=[problema(500, "error-interno", "se cayó")])
    with levantar(guion) as falso, pytest.raises(EnvioFallido, match="500"):
        transporte_de(falso).enviar((cierre(0),))


def test_sin_servidor_del_otro_lado_es_un_envio_fallido() -> None:
    """El túnel: nadie escucha en ese puerto. Es el caso más común del día en un camión."""
    with levantar(Guion()) as falso:
        url = falso.url
    transporte = TransporteHTTP(url, EQUIPO, SECRETO, tiempo_limite_s=2.0)
    with pytest.raises(EnvioFallido, match="no se pudo entregar"):
        transporte.enviar((cierre(0),))


# --------------------------------------------------------------------------- el recibo


def test_el_recibo_separa_aceptado_de_rechazado_de_silencio() -> None:
    """Los tres finales del ADR 028 en una respuesta, que es como van a llegar."""
    uno, dos, tres = cierre(0), latido(1), cierre(2)
    guion = Guion(
        token=[token_ok()],
        eventos=[
            recibo(
                (str(uno.event_id),),
                (
                    {
                        "indice": 1,
                        "event_id": str(dos.event_id),
                        "type": "urn:swq:error:seq-repetida",
                        "detail": "esa seq ya está usada",
                    },
                ),
            )
        ],
    )
    with levantar(guion) as falso:
        resultado = transporte_de(falso).enviar((uno, dos, tres))

        assert resultado.aceptados == (uno.event_id,)
        assert resultado.ids_rechazados == (dos.event_id,)
        assert resultado.rechazados[0].tipo == "seq-repetida"
        assert tres.event_id not in resultado.aceptados + resultado.ids_rechazados


def test_un_rechazo_sin_event_id_no_se_puede_borrar_y_no_se_inventa() -> None:
    """El evento tan malo que no tiene un id confiable: queda en el recibo para el log, y
    `ids_rechazados` no lo trae, porque borrar por adivinanza borra el evento de al lado."""
    guion = Guion(
        token=[token_ok()],
        eventos=[
            recibo(
                rechazados=(
                    {
                        "indice": 0,
                        "type": "urn:swq:error:evento-ilegible",
                        "detail": "no es un objeto de evento",
                    },
                )
            )
        ],
    )
    with levantar(guion) as falso:
        resultado = transporte_de(falso).enviar((cierre(0),))

        assert len(resultado.rechazados) == 1
        assert resultado.rechazados[0].event_id is None
        assert resultado.ids_rechazados == ()


def test_un_id_aceptado_que_no_es_un_uuid_no_cuenta_como_aceptado() -> None:
    """Estricto para aceptar y laxo para rechazar: lo que no se entiende se reencola, que
    es el final seguro. Tomar por entregado algo que no lo está es la pérdida silenciosa."""
    evento = cierre(0)
    guion = Guion(token=[token_ok()], eventos=[recibo(("no-soy-un-uuid", str(uuid4())))])
    with levantar(guion) as falso:
        resultado = transporte_de(falso).enviar((evento,))

        assert evento.event_id not in resultado.aceptados
        assert len(resultado.aceptados) == 1


def test_un_recibo_que_no_es_json_es_un_envio_fallido() -> None:
    """Un proxy que devuelve HTML con estado 200. Pasa, y no puede contar como entrega."""
    guion = Guion(token=[token_ok()], eventos=[Respuesta(200, b"<html>502 Bad Gateway</html>")])
    with levantar(guion) as falso, pytest.raises(EnvioFallido, match="no es JSON"):
        transporte_de(falso).enviar((cierre(0),))


# --------------------------------------------------- el equipo encima del cliente real


class Eco(Guion):
    """Un servidor que confirma exactamente lo que recibió. El camino feliz honesto."""

    def siguiente(self, ruta: str) -> Respuesta:
        if ruta != "/v1/eventos":
            return super().siguiente(ruta)
        return recibo(tuple(sobre["event_id"] for sobre in self.entregas[-1].cuerpo))


class Mudo(Guion):
    """Un servidor que contesta 200 y no menciona ningún evento. Es legal y es el peor
    caso para el equipo: no puede distinguirlo de un lote que no entró."""

    def siguiente(self, ruta: str) -> Respuesta:
        return super().siguiente(ruta) if ruta != "/v1/eventos" else recibo()


def _equipo_contra(falso: Falso) -> Equipo:
    equipo = Equipo(transporte_de(falso), reloj=reloj_de(), outbox=Outbox())
    equipo.emitir(CIERRE)
    equipo.avanzar(1_000)
    equipo.emitir(CIERRE)
    return equipo


def test_el_equipo_vacia_la_cola_contra_el_servidor_de_verdad() -> None:
    """El lazo completo por un socket: emitir, enviar, confirmar, cola en cero."""
    with levantar(Eco(token=[token_ok()])) as falso:
        equipo = _equipo_contra(falso)

        assert equipo.enviar() == 2
        assert len(equipo.outbox) == 0


def test_lo_que_el_servidor_no_menciona_vuelve_a_la_cola() -> None:
    """El silencio es reintento, nunca pérdida. Es la mitad del ADR 028 que no se ve."""
    with levantar(Mudo(token=[token_ok()])) as falso:
        equipo = _equipo_contra(falso)

        assert equipo.enviar() == 0
        assert len(equipo.outbox) == 2
        assert equipo.intentos_fallidos == 1


def test_un_equipo_revocado_deja_de_hablar_y_no_vuelve() -> None:
    """La conducta que el `ServidorEnMemoria` no podía provocar y que importa de verdad."""
    guion = Guion(
        token=[token_ok()], eventos=[problema(403, "equipo-revocado", "ya no es de la flota")]
    )
    with levantar(guion) as falso:
        equipo = Equipo(transporte_de(falso), reloj=reloj_de(), outbox=Outbox())
        equipo.emitir(CIERRE)

        assert equipo.enviar() == 0
        assert equipo.revocado
        assert not equipo.puede_enviar
        # La cola no se vacía: si el equipo vuelve a la flota, lo suyo sigue ahí.
        assert len(equipo.outbox) == 1
        assert equipo.drenar() == 0
        assert len(guion.rutas("eventos")) == 1


class Rechazador(Guion):
    """Un servidor que rechaza de forma definitiva todo lo que le llega."""

    def siguiente(self, ruta: str) -> Respuesta:
        if ruta != "/v1/eventos":
            return super().siguiente(ruta)
        return recibo(
            rechazados=tuple(
                {
                    "indice": indice,
                    "event_id": sobre["event_id"],
                    "type": "urn:swq:error:seq-repetida",
                    "detail": "esa seq ya está usada",
                }
                for indice, sobre in enumerate(self.entregas[-1].cuerpo)
            )
        )


def test_un_evento_rechazado_se_borra_y_se_cuenta_como_perdida() -> None:
    """Sin esto, un evento inválido se reintenta para siempre ocupando el lugar de los que
    sí van a entrar. La pérdida se cuenta aparte del descarte por cola llena (ADR 028)."""
    with levantar(Rechazador(token=[token_ok()])) as falso:
        equipo = Equipo(transporte_de(falso), reloj=reloj_de(), outbox=Outbox())
        evento = equipo.emitir(CIERRE)

        assert equipo.enviar() == 0
        assert len(equipo.outbox) == 0
        assert equipo.outbox.rechazados[evento.kind] == 1
        assert sum(equipo.outbox.descartados.values()) == 0
