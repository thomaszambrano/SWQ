"""El worker: lo que convierte un evento aceptado en un caso que alguien atiende.

Es el tercer servicio y el que hace producto. La ingesta guarda evidencia y no opina; la
consola muestra trabajo y no fabrica evidencia; en el medio falta alguien que decida **qué
hay que atender**, y ése es esto.

Lee la tabla `outbox` —que la ingesta escribe en la misma transacción que acepta un evento—
y atiende dos temas:

| Tema | Qué hace |
| --- | --- |
| `event_ingested` | Agrupa el evento en un caso, si es una detección (ADR 030) |
| `sequence_gap` | Vuelve a mirar el hueco y dice si está explicado (ADR 020) |

`device_silent` y `case_sla_due` todavía no tienen manejador. Sus filas no se publican: suben
`attempts` y se quedan pendientes, que es la forma de que se vean en vez de desaparecer.

| Archivo | Qué decide |
| --- | --- |
| `reglas.py` | La regla de agrupación como valor configurable, y los parámetros del lazo |
| `lazo.py` | Cómo se reclama una fila del outbox y cuándo se marca procesada (ADR 029) |
| `casos.py` | A qué caso pertenece un evento y qué severidad le toca (ADR 030) |
| `huecos.py` | Si un hueco en `seq` se llenó, está explicado, o es pérdida sin explicar |
| `turnos.py` | Resolver el `driver_ref` del turno al conductor, que la ingesta no puede |
| `__main__.py` | El proceso: el motor, la regla, y `SIGTERM` sin matar la fila en curso |
"""

from .casos import Efecto, agrupar
from .huecos import Veredicto, revisar_hueco
from .lazo import Aviso, Tanda, TemaSinManejador, correr, una_pasada
from .reglas import ReglaDeAgrupacion, ReglaDelWorker
from .turnos import reconciliar_conductor

__all__ = [
    "Aviso",
    "Efecto",
    "ReglaDeAgrupacion",
    "ReglaDelWorker",
    "Tanda",
    "TemaSinManejador",
    "Veredicto",
    "agrupar",
    "correr",
    "reconciliar_conductor",
    "revisar_hueco",
    "una_pasada",
]
