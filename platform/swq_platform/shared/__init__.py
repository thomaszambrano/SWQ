"""El andamiaje común de los servicios de servidor.

Lo que vive acá es lo que `ingest-api` y `ops-api` tienen que hacer igual, y que si cada
uno hiciera por su cuenta terminaría distinto: la forma de un error, de dónde sale la
configuración, cómo se identifica una petición en el registro y quién abre y cierra la
transacción. Es el `shared/` del backend anterior, rescatado por partes y con las razones
escritas.

Lo que **no** vive acá: reglas de negocio. Este paquete no sabe qué es un evento ni qué es
un caso, y esa ignorancia es lo que permite que los dos servicios lo compartan sin que uno
arrastre al otro.
"""

from .app import Conexion, conexion, crear_app
from .basedatos import conexion_de, crear_motor
from .configuracion import Configuracion, Entorno, desde_el_entorno, para_pruebas
from .errores import ErrorDeServicio, problema
from .peticion import Peticion, actual

__all__ = [
    "Conexion",
    "Configuracion",
    "Entorno",
    "ErrorDeServicio",
    "Peticion",
    "actual",
    "conexion",
    "conexion_de",
    "crear_app",
    "crear_motor",
    "desde_el_entorno",
    "para_pruebas",
    "problema",
]
