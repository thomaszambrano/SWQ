"""El arnés de reproducción: entra un clip anotado con su stream de eventos, sale un número.

El orden del ADR 008 invertido respecto al proyecto anterior: **el arnés antes que el
detector.** Si el detector se construye primero, él define qué se mide, y entonces cada
versión nueva se ve mejor que la anterior por razones que nadie puede auditar.

Nada de esto abre un video todavía. Las métricas son funciones sobre una anotación y una
lista de eventos del contrato, así que corren en CI desde hoy, sin cámara y sin datasets.

    corrida = Corrida(anotacion=..., eventos=..., inicio_del_clip=..., procedencia=...)
    print(evaluar(corrida).a_markdown())
"""

from .corrida import Corrida, Procedencia
from .metricas import (
    DESFASE_TOLERADO_MS,
    ESTADOS_CONFIABLES,
    ESTADOS_SIN_ROSTRO,
    TOLERANCIA_MS,
    Cobertura,
    ComparacionPerclos,
    Deteccion,
    Emparejamiento,
    EpisodioDetectado,
    Latencias,
    comparar_perclos,
    detecciones,
    emparejar,
    latencias,
    offset_ms,
    perdidas_de_rostro,
    por_hora,
    reconstruir_cobertura,
    transiciones,
)
from .referencia import (
    DURACION_MINIMA_MS,
    KIND_ESPERADO,
    Anotacion,
    Denominador,
    Episodio,
    Modelo,
    TipoEpisodio,
    VentanaPerclos,
)
from .reporte import Reporte, Tasa, evaluar

__all__ = [
    "DESFASE_TOLERADO_MS",
    "DURACION_MINIMA_MS",
    "ESTADOS_CONFIABLES",
    "ESTADOS_SIN_ROSTRO",
    "KIND_ESPERADO",
    "TOLERANCIA_MS",
    "Anotacion",
    "Cobertura",
    "ComparacionPerclos",
    "Corrida",
    "Denominador",
    "Deteccion",
    "Emparejamiento",
    "Episodio",
    "EpisodioDetectado",
    "Latencias",
    "Modelo",
    "Procedencia",
    "Reporte",
    "Tasa",
    "TipoEpisodio",
    "VentanaPerclos",
    "comparar_perclos",
    "detecciones",
    "emparejar",
    "evaluar",
    "latencias",
    "offset_ms",
    "perdidas_de_rostro",
    "por_hora",
    "reconstruir_cobertura",
    "transiciones",
]
