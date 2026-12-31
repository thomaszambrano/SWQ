"""Las reglas del worker, como valores y no como constantes en el cuerpo de una función.

La de agrupación es la que importa (ADR 030): **cuándo dos eventos son el mismo caso.**
`ARQUITECTURA.md` §6 la dejó pendiente con el motivo puesto —«hay que hacerlo explícito y
configurable, porque es la regla que decide si la consola es usable»— y éste es el lugar
donde queda explícita.

Que sea un valor y no un módulo de constantes tiene una consecuencia práctica: una prueba
arma la regla que necesita —una ventana de dos segundos, un tope de un minuto— y no tiene
que esperar diez minutos de reloj ni parchear nada. Es la misma razón por la que
`shared/configuracion.py` se pasa a la fábrica de la aplicación en vez de leerse en el
import.

Los valores iniciales no son una verdad: son el punto de partida para discutir con la
primera flota. Están tabulados con su porqué en el ADR 030.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Self

from swq_contracts import Severity

from ..db.enums import ORDEN_DE_SEVERIDAD

PREFIJO = "SWQ_"

ORDEN = ORDEN_DE_SEVERIDAD
"""De menos a más grave. Es el orden que `severidad_del_caso` usa para decir «el peor».

Vive en `db/enums.py` y no acá porque la cola de `ops-api` ordena por lo mismo: el contrato
declara los tres valores pero no que uno sea mayor que otro, y esa opinión es una sola."""


@dataclass(frozen=True, slots=True)
class ReglaDeAgrupacion:
    """Cuándo dos eventos son el mismo caso, y qué severidad le toca (ADR 030)."""

    ventana: timedelta = timedelta(minutes=10)
    """Distancia máxima entre el evento nuevo y el **último** del caso.

    Se mide desde el último y no desde la apertura: así una ráfaga continua se queda en un
    solo caso mientras el conductor siga produciendo eventos, y el caso se cierra a la
    agrupación cuando pasan `ventana` minutos de calma. Medida desde la apertura, una
    ventana de diez minutos partiría en dos cualquier episodio de once.
    """

    tope: timedelta = timedelta(minutes=60)
    """Edad máxima del caso al que un evento se puede pegar.

    Es lo que impide que la cadena crezca para siempre. Sin esto, un conductor cansado toda
    la noche produce un caso que nunca termina, y un caso que no termina no es trabajo: es
    un tablero. Pasado el tope, el evento siguiente abre un caso nuevo, y dos casos
    consecutivos del mismo turno son la señal de que hay que interrumpir el turno.
    """

    eventos_para_escalar: int = 3
    """Cuántos eventos de `warning` o más suben la severidad del caso un escalón."""

    sla_critico: timedelta = timedelta(minutes=5)
    sla_advertencia: timedelta = timedelta(minutes=30)
    sla_informativo: timedelta = timedelta(hours=4)
    """El plazo para atender, por severidad. El del crítico es el tiempo que tarda una
    llamada; si fuera más corto, estaría vencido antes de que alguien alcance el teléfono y
    el indicador dejaría de medir nada."""

    def plazo(self, severidad: str) -> timedelta:
        if severidad == Severity.CRITICAL:
            return self.sla_critico
        if severidad == Severity.WARNING:
            return self.sla_advertencia
        return self.sla_informativo

    def severidad_del_caso(self, severidades: list[str]) -> str:
        """La del peor de sus eventos, y la cantidad sube **un escalón, nunca dos.**

        Dos advertencias no son una crítica —puede ser el mismo bache dos veces— y tres en
        una ventana sí. `critical` es el techo: un caso ya crítico no escala porque no hay
        a dónde, y la cantidad se ve igual en la lista de eventos del caso.
        """
        if not severidades:
            return str(Severity.INFO)
        peor = max(severidades, key=_rango)
        if peor == Severity.CRITICAL:
            return str(Severity.CRITICAL)
        graves = sum(
            1 for severidad in severidades if _rango(severidad) >= _rango(Severity.WARNING)
        )
        if graves >= self.eventos_para_escalar:
            return str(ORDEN[min(_rango(peor) + 1, len(ORDEN) - 1)])
        return peor


@dataclass(frozen=True, slots=True)
class ReglaDelBarrido:
    """Cuándo un caso vencido pasa a estar abandonado (ADR 031).

    Es la otra mitad del plazo. `ReglaDeAgrupacion` decide cuándo **vence** un caso, que es
    lo que ordena la cola de la consola; esto decide cuándo el sistema deja de esperar a
    que alguien lo atienda, que es lo único que una consulta no puede hacer sola.
    """

    tope_de_abandono: timedelta = timedelta(hours=12)
    """Cuánto después del plazo se cierra solo un caso que nadie tocó.

    Doce horas y no una: el caso tiene que haber pasado un cambio de turno entero sin que
    nadie lo mirara. Un caso vencido hace diez minutos no está abandonado, está tarde, y eso
    la cola ya lo muestra. Lo que se cierra es aquello por lo que ya nadie va a llamar:
    marcarle a un conductor por un cabeceo de anteayer no es atender nada, y dejarlo en la
    cola es cómo el despachador deja de leerla.
    """

    casos_por_barrido: int = 200
    """Tope de casos que un barrido cierra. Es lo mismo que `filas_por_pasada` en el lazo:
    que el barrido termine. Un worker que arranca después de una semana caído no se puede
    quedar en el primero."""

    intervalo_s: float = 60.0
    """Cada cuánto se barre. Un minuto contra un tope de doce horas es de sobra, y es lo
    bastante barato como para no pensarlo: una consulta por el índice `ix_cases_abiertos`."""


@dataclass(frozen=True, slots=True)
class ReglaDelWorker:
    """Todo lo que el proceso necesita saber, leído al arrancar y pasado a los manejadores."""

    agrupacion: ReglaDeAgrupacion = ReglaDeAgrupacion()
    barrido: ReglaDelBarrido = ReglaDelBarrido()

    margen_del_hueco: int = 50
    """Cuántos `seq` a cada lado de un hueco se miran buscando la falla que lo explica.

    Un equipo que llena su outbox anuncia el primer descarte con un `device_fault`
    (ADR 020), y ese anuncio no cae exactamente en el borde del hueco: el aviso se emite
    cuando la cola se llena y lo descartado viene después. El margen es lo que convierte
    «hay una falla cerca» en una consulta acotada en vez de un recorrido del histórico.
    """

    filas_por_pasada: int = 200
    """Tope de filas del outbox por pasada. No es rendimiento: es que una pasada termine.
    Sin tope, un worker que arranca después de un día caído se queda en la primera pasada
    y nunca llega a reportar que está vivo."""

    intervalo_s: float = 5.0
    """Cuánto espera entre pasadas cuando no quedó nada pendiente. Si la pasada llenó el
    tope, la siguiente arranca de inmediato: hay cola, y dormir con cola es latencia
    regalada."""

    @classmethod
    def desde_el_entorno(cls, entorno: Mapping[str, str] | None = None) -> Self:
        """La regla del proceso. Se lee al arrancar, nunca al importar el módulo."""
        variables = os.environ if entorno is None else entorno
        return cls(
            agrupacion=ReglaDeAgrupacion(
                ventana=_minutos(variables, "VENTANA_DE_AGRUPACION_MIN", 10),
                tope=_minutos(variables, "TOPE_DEL_CASO_MIN", 60),
                eventos_para_escalar=_entero(variables, "EVENTOS_PARA_ESCALAR", 3),
                sla_critico=_minutos(variables, "SLA_CRITICO_MIN", 5),
                sla_advertencia=_minutos(variables, "SLA_ADVERTENCIA_MIN", 30),
                sla_informativo=_minutos(variables, "SLA_INFORMATIVO_MIN", 240),
            ),
            barrido=ReglaDelBarrido(
                tope_de_abandono=_minutos(variables, "TOPE_DE_ABANDONO_MIN", 720),
                casos_por_barrido=_entero(variables, "CASOS_POR_BARRIDO", 200),
                intervalo_s=_numero(variables, "INTERVALO_DEL_BARRIDO_S", 60.0),
            ),
            margen_del_hueco=_entero(variables, "MARGEN_DEL_HUECO", 50),
            filas_por_pasada=_entero(variables, "FILAS_POR_PASADA", 200),
            intervalo_s=_numero(variables, "INTERVALO_DEL_WORKER_S", 5.0),
        )


def _rango(severidad: str) -> int:
    """Una severidad desconocida se trata como la más baja y no revienta: la base ya la
    restringe a las tres del contrato, y si alguna vez entra una cuarta, un caso con
    severidad baja es mejor que un worker detenido."""
    try:
        return ORDEN.index(Severity(severidad))
    except ValueError:
        return 0


def _minutos(variables: Mapping[str, str], nombre: str, omision: int) -> timedelta:
    return timedelta(minutes=_numero(variables, nombre, float(omision)))


def _entero(variables: Mapping[str, str], nombre: str, omision: int) -> int:
    numero = _numero(variables, nombre, float(omision))
    if numero != int(numero):
        raise ValueError(f"{PREFIJO}{nombre} tiene que ser entero y vino {numero}")
    return int(numero)


def _numero(variables: Mapping[str, str], nombre: str, omision: float) -> float:
    """Un valor mal escrito es un error de despliegue y falla al arrancar.

    Caer al valor por omisión sería peor: la flota correría con la ventana de siempre
    mientras alguien cree que la cambió, y eso no deja ninguna señal.
    """
    valor = variables.get(f"{PREFIJO}{nombre}")
    if valor is None or not valor.strip():
        return omision
    try:
        numero = float(valor)
    except ValueError:
        raise ValueError(f"{PREFIJO}{nombre}={valor!r} no es un número") from None
    if numero <= 0:
        raise ValueError(f"{PREFIJO}{nombre} tiene que ser positivo y vino {numero}")
    return numero
