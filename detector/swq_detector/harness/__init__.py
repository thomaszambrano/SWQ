"""El arnés de reproducción: entra un clip anotado con su stream de eventos, sale un número.

El orden del ADR 008 invertido respecto al proyecto anterior: **el arnés antes que el
detector.** Si el detector se construye primero, él define qué se mide, y entonces cada
versión nueva se ve mejor que la anterior por razones que nadie puede auditar.

Nada de esto abre un video todavía. Las métricas son funciones sobre una anotación y una
lista de eventos del contrato, así que corren en CI desde hoy, sin cámara y sin datasets.

    corrida = Corrida(anotacion=..., eventos=..., inicio_del_clip=..., procedencia=...)
    print(evaluar(corrida).a_markdown())

Lo mismo sin escribir Python, sobre una carpeta con las tres piezas que describe `archivos`:

    python -m swq_detector.harness evaluar corridas/nocturno-01
"""

from .acuerdo import (
    PARES_MINIMOS,
    SOLAPE_MINIMO,
    Acuerdo,
    Par,
    comparar_anotaciones,
    iou,
)
from .archivos import (
    ANOTACION,
    EVENTOS,
    MANIFIESTO,
    CorridaInvalida,
    cargar_anotacion,
    cargar_corrida,
    cargar_eventos,
    guardar_corrida,
)
from .corrida import Corrida, Procedencia
from .metricas import (
    DESFASE_TOLERADO_MS,
    ESTADOS_CONFIABLES,
    ESTADOS_LAXOS,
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
    percentil,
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
    "ANOTACION",
    "DESFASE_TOLERADO_MS",
    "DURACION_MINIMA_MS",
    "ESTADOS_CONFIABLES",
    "ESTADOS_LAXOS",
    "ESTADOS_SIN_ROSTRO",
    "EVENTOS",
    "KIND_ESPERADO",
    "MANIFIESTO",
    "PARES_MINIMOS",
    "SOLAPE_MINIMO",
    "TOLERANCIA_MS",
    "Acuerdo",
    "Anotacion",
    "Cobertura",
    "ComparacionPerclos",
    "Corrida",
    "CorridaInvalida",
    "Denominador",
    "Deteccion",
    "Emparejamiento",
    "Episodio",
    "EpisodioDetectado",
    "Latencias",
    "Modelo",
    "Par",
    "Procedencia",
    "Reporte",
    "Tasa",
    "TipoEpisodio",
    "VentanaPerclos",
    "cargar_anotacion",
    "cargar_corrida",
    "cargar_eventos",
    "comparar_anotaciones",
    "comparar_perclos",
    "detecciones",
    "emparejar",
    "evaluar",
    "guardar_corrida",
    "iou",
    "latencias",
    "offset_ms",
    "percentil",
    "perdidas_de_rostro",
    "por_hora",
    "reconstruir_cobertura",
    "transiciones",
]
