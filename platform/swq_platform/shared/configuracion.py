"""De dónde salen los parámetros de un servicio, y cuándo se leen.

**Perezoso, igual que `db/dsn.py`, y por la misma razón:** importar un módulo no puede
exigir que el entorno ya esté armado. Una prueba conoce el DSN del Postgres efímero recién
cuando el clúster arrancó, y eso pasa mucho después de los imports. Un `Configuracion()`
construido a nivel de módulo convierte cada import en una dependencia del entorno, y
entonces `pytest --collect-only` falla en una máquina sin base.

El otro motivo es menos visible y más caro: una configuración congelada en el import no se
puede sustituir en una prueba sin monkeypatch. Acá la configuración es un valor que se
**pasa** a la fábrica de la aplicación, así que una prueba arma la suya y no toca el
entorno del proceso.

Nada de esto lee secretos de un archivo. El DSN y lo que venga después salen de variables
de entorno, que es lo que inyecta el orquestador; un `.env` en el repositorio es
exactamente el hueco que dejó el sistema anterior.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import StrEnum


class Entorno(StrEnum):
    """Dónde corre esto. Decide tres cosas y ninguna es cosmética: si el detalle de un
    error sale al cliente, si la documentación interactiva está publicada, y si el
    registro sale en JSON o legible."""

    DESARROLLO = "desarrollo"
    PRUEBAS = "pruebas"
    PRODUCCION = "produccion"

    @property
    def es_produccion(self) -> bool:
        return self is Entorno.PRODUCCION


PREFIJO = "SWQ_"

MAXIMO_DE_EVENTOS_POR_LOTE = 500
"""Tope de eventos en un solo `POST`. No es una cifra de rendimiento: es el tamaño del
daño que puede hacer un equipo con el firmware roto, y el tope de lo que se pierde si la
transacción falla. El equipo ya reintenta lo que no se confirmó, así que un lote más chico
no pierde nada — sólo cuesta más viajes."""

MAXIMO_DE_BYTES_POR_PETICION = 4 * 1024 * 1024
"""Tope del cuerpo, antes de parsearlo. Sin esto, un `Content-Length` de un gigabyte se
convierte en un gigabyte de memoria del servidor antes de que ninguna validación opine."""


@dataclass(frozen=True, slots=True)
class Configuracion:
    """Lo que un servicio necesita saber de su entorno. Inmutable a propósito: que algo la
    cambie a mitad de una petición es un modo de falla que no vale la pena tener."""

    servicio: str
    entorno: Entorno
    version: str
    nivel_de_registro: str
    maximo_de_eventos_por_lote: int = MAXIMO_DE_EVENTOS_POR_LOTE
    maximo_de_bytes_por_peticion: int = MAXIMO_DE_BYTES_POR_PETICION

    @property
    def publica_documentacion(self) -> bool:
        """La documentación interactiva de OpenAPI, fuera de producción.

        En `ingest-api` no es una cuestión de pudor: el servicio está expuesto a los
        equipos en campo, y `/docs` le enumera a cualquiera la forma exacta de todo lo que
        acepta. Fuera de producción es lo contrario, la forma más rápida de ver si un
        endpoint quedó como se pensaba.
        """
        return not self.entorno.es_produccion

    @property
    def revela_el_detalle_del_error(self) -> bool:
        """Si el mensaje de una excepción inesperada viaja al cliente.

        Nunca en producción: el texto de un error de SQLAlchemy trae el SQL, y a veces los
        valores. Lo que sí viaja siempre es el `request_id`, que es lo que hace falta para
        encontrar el error completo en el registro sin publicarlo.
        """
        return not self.entorno.es_produccion


def desde_el_entorno(servicio: str, entorno: dict[str, str] | None = None) -> Configuracion:
    """La configuración del proceso. Se llama al **crear** la aplicación, no al importar."""
    variables = os.environ if entorno is None else entorno
    return Configuracion(
        servicio=servicio,
        entorno=_entorno(variables.get(f"{PREFIJO}ENTORNO")),
        version=variables.get(f"{PREFIJO}VERSION", "0.0.0"),
        nivel_de_registro=variables.get(f"{PREFIJO}NIVEL_DE_REGISTRO", "INFO").upper(),
        maximo_de_eventos_por_lote=_entero(
            variables.get(f"{PREFIJO}MAXIMO_DE_EVENTOS_POR_LOTE"), MAXIMO_DE_EVENTOS_POR_LOTE
        ),
        maximo_de_bytes_por_peticion=_entero(
            variables.get(f"{PREFIJO}MAXIMO_DE_BYTES_POR_PETICION"), MAXIMO_DE_BYTES_POR_PETICION
        ),
    )


def para_pruebas(servicio: str = "pruebas", **cambios: object) -> Configuracion:
    """Una configuración completa sin tocar el entorno del proceso."""
    base = {
        "servicio": servicio,
        "entorno": Entorno.PRUEBAS,
        "version": "0.0.0-pruebas",
        "nivel_de_registro": "WARNING",
    }
    return Configuracion(**{**base, **cambios})  # type: ignore[arg-type]


def _entorno(valor: str | None) -> Entorno:
    """Un entorno desconocido es un error de despliegue, y tratarlo como desarrollo es la
    forma de publicar `/docs` en producción por una errata."""
    if valor is None or not valor.strip():
        return Entorno.DESARROLLO
    try:
        return Entorno(valor.strip().lower())
    except ValueError:
        conocidos = ", ".join(e.value for e in Entorno)
        raise ValueError(
            f"{PREFIJO}ENTORNO={valor!r} no existe; los que hay: {conocidos}"
        ) from None


def _entero(valor: str | None, predeterminado: int) -> int:
    if valor is None or not valor.strip():
        return predeterminado
    try:
        numero = int(valor)
    except ValueError:
        raise ValueError(f"se esperaba un entero y vino {valor!r}") from None
    if numero <= 0:
        raise ValueError(f"se esperaba un entero positivo y vino {numero}")
    return numero
