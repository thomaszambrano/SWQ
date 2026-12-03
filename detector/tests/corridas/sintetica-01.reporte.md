# Corrida — `sintetica-01`

> **Esto no cuenta como resultado de detección.** Procedencia: `sintetico` (ADR 012). Sirve para probar el camino del dato, no la calidad del detector.

| | |
|---|---|
| Clip | 300,0 s a 30,0 fps |
| Detector | `0.1.0` · umbrales `0.1.0` |
| Procedencia | `sintetico` |
| Denominador | `conduccion_anotada`, 240,0 s |
| Cobertura | 86,7% (260,0 s confiables de 300,0 s) |
| Cobertura laxa | 100,0% (300,0 s viendo, aunque dudando) |
| Tolerancia de emparejamiento | ±1500 ms |

## Tasas

| Métrica | Cuenta y tasas |
|---|---|
| Falsas alarmas | 1 → 15,00/h · 13,85/h monitoreada |
| Pérdidas de rostro | 0 → 0,00/h · 0,00/h monitoreada |

## Detección

| | |
|---|---|
| Episodios etiquetados | 5 |
| Detectados | 4 (80,0%) |
| Perdidos | 1 |
| Duplicados | 1 |
| Latencia | mín 200 ms · p50 400 ms · p95 2000 ms · máx 2000 ms |

## PERCLOS contra referencia

| | |
|---|---|
| Ventanas | 5 |
| Error absoluto medio | 0,022 |
| Sesgo | 0,002 |
| Error máximo | 0,030 |

## Avisos

- la tolerancia de emparejamiento es la de por omisión (±1500 ms), que el ADR 019 eligió por orden de magnitud y no está medida: el número correcto sale de la dispersión entre dos etiquetadores (`acuerdo.comparar_anotaciones`), y hasta tenerlo la tasa de detección y la de falsas alarmas dependen de una constante elegida a ojo. `sensibilidad` dice cuánto decide esa constante en este clip
- 1 evento cayó dentro de un episodio ya emparejado: eso no es falsa alarma, es histéresis que el conductor sí escucha
