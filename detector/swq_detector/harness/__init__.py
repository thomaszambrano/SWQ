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

Y al revés: el equipo simulado tocando un clip anotado produce la corrida que se mide, con
el resultado conocido de antemano por la `Fidelidad` que se le escribió (`libreto`).

    corrida = reproducir(anotacion, fidelidad=Fidelidad(latencia_ms=400, pierde=(3,)))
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
from .etiquetado import (
    REAPERTURA_MINIMA_MS,
    TIPOS_DE_MARCA,
    UMBRAL_CIERRE_MS,
    UMBRAL_MIRADA_MS,
    VENTANA_PERCLOS_S,
    Cierre,
    EtiquetadoInvalido,
    Hoja,
    Tramo,
    anotacion_de_hoja,
    cargar_hoja,
    episodios_de_cierre,
    episodios_de_mirada,
    leer_hoja,
    perclos_de_cierres,
    unir_cierres,
)
from .libreto import (
    CONDUCTOR,
    INICIO_POR_OMISION,
    LATIDO_MS,
    PAYLOAD_POR_TIPO,
    Fidelidad,
    LibretoInvalido,
    corrida_de,
    perclos_del_detector,
    reproducir,
    tocar,
)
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
from .sensibilidad import (
    SALTO_QUE_IMPORTA,
    TOLERANCIAS,
    Punto,
    Sensibilidad,
    barrido,
)

__all__ = [
    "ANOTACION",
    "CONDUCTOR",
    "DESFASE_TOLERADO_MS",
    "DURACION_MINIMA_MS",
    "ESTADOS_CONFIABLES",
    "ESTADOS_LAXOS",
    "ESTADOS_SIN_ROSTRO",
    "EVENTOS",
    "INICIO_POR_OMISION",
    "KIND_ESPERADO",
    "LATIDO_MS",
    "MANIFIESTO",
    "PARES_MINIMOS",
    "PAYLOAD_POR_TIPO",
    "REAPERTURA_MINIMA_MS",
    "SALTO_QUE_IMPORTA",
    "SOLAPE_MINIMO",
    "TIPOS_DE_MARCA",
    "TOLERANCIAS",
    "TOLERANCIA_MS",
    "UMBRAL_CIERRE_MS",
    "UMBRAL_MIRADA_MS",
    "VENTANA_PERCLOS_S",
    "Acuerdo",
    "Anotacion",
    "Cierre",
    "Cobertura",
    "ComparacionPerclos",
    "Corrida",
    "CorridaInvalida",
    "Denominador",
    "Deteccion",
    "Emparejamiento",
    "Episodio",
    "EpisodioDetectado",
    "EtiquetadoInvalido",
    "Fidelidad",
    "Hoja",
    "Latencias",
    "LibretoInvalido",
    "Modelo",
    "Par",
    "Procedencia",
    "Punto",
    "Reporte",
    "Sensibilidad",
    "Tasa",
    "TipoEpisodio",
    "Tramo",
    "VentanaPerclos",
    "anotacion_de_hoja",
    "barrido",
    "cargar_anotacion",
    "cargar_corrida",
    "cargar_eventos",
    "cargar_hoja",
    "comparar_anotaciones",
    "comparar_perclos",
    "corrida_de",
    "detecciones",
    "emparejar",
    "episodios_de_cierre",
    "episodios_de_mirada",
    "evaluar",
    "guardar_corrida",
    "iou",
    "latencias",
    "leer_hoja",
    "offset_ms",
    "percentil",
    "perclos_de_cierres",
    "perclos_del_detector",
    "perdidas_de_rostro",
    "por_hora",
    "reconstruir_cobertura",
    "reproducir",
    "tocar",
    "transiciones",
    "unir_cierres",
]
