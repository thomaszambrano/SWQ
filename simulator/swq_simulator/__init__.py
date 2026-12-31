"""El equipo falso: produce el mismo contrato que producirá el equipo real (ADR 012).

Sirve para terminar y medir el lado servidor antes de tener hardware, y para darle streams
al arnés. La regla que lo acompaña no se negocia: **ningún número que salga de acá cuenta
como resultado de detección.** Prueba el sistema —outbox, reintentos, reloj desviado, tipos
desconocidos—, no la calidad del detector. El arnés lo hace cumplir con `Procedencia`.

Y la otra regla, del README del paquete: si el simulador puede hacer algo que el equipo real
no podría, deja de servir para probar.
"""

from .entrega import TransporteHTTP
from .equipo import (
    DETECTOR,
    EQUIPO,
    ESPERA_BASE_MS,
    ESPERA_MAXIMA_MS,
    LOTE,
    RAZON_POR_ESTADO,
    UMBRALES,
    Equipo,
    EquipoInconsistente,
)
from .eventos import SEVERIDAD_POR_TIPO, armar, severidad_de
from .hostilidad import SEMILLA, Hostilidad, RedHostil, como_tipo_desconocido
from .outbox import (
    CLASE_POR_TIPO,
    Clase,
    Outbox,
    clase_de,
    tipos_del_contrato,
)
from .reloj import Reloj, RelojInconsistente, reloj_de
from .transporte import (
    EnvioFallido,
    EquipoRevocado,
    Rechazo,
    Recibo,
    ServidorEnMemoria,
    Transporte,
)

__all__ = [
    "CLASE_POR_TIPO",
    "DETECTOR",
    "EQUIPO",
    "ESPERA_BASE_MS",
    "ESPERA_MAXIMA_MS",
    "LOTE",
    "RAZON_POR_ESTADO",
    "SEMILLA",
    "SEVERIDAD_POR_TIPO",
    "UMBRALES",
    "Clase",
    "EnvioFallido",
    "Equipo",
    "EquipoInconsistente",
    "EquipoRevocado",
    "Hostilidad",
    "Outbox",
    "Rechazo",
    "Recibo",
    "RedHostil",
    "Reloj",
    "RelojInconsistente",
    "ServidorEnMemoria",
    "Transporte",
    "TransporteHTTP",
    "armar",
    "clase_de",
    "como_tipo_desconocido",
    "reloj_de",
    "severidad_de",
    "tipos_del_contrato",
]
