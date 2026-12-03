# Corrida — `simulada-01`

> **Esto no cuenta como resultado de detección.** Procedencia: `simulador` (ADR 012). Sirve para probar el camino del dato, no la calidad del detector.

| | |
|---|---|
| Clip | 600,0 s a 30,0 fps |
| Detector | `0.1.0` · umbrales `0.1.0` |
| Procedencia | `simulador` |
| Denominador | `conduccion_anotada`, 540,0 s |
| Cobertura | 90,0% (540,0 s confiables de 600,0 s) |
| Cobertura laxa | 90,0% (540,0 s viendo, aunque dudando) |
| Tolerancia de emparejamiento | ±1500 ms |

## Tasas

| Métrica | Cuenta y tasas |
|---|---|
| Falsas alarmas | 2 → 13,33/h · 13,33/h monitoreada |
| Pérdidas de rostro | 0 → 0,00/h · 0,00/h monitoreada |

## Detección

| | |
|---|---|
| Episodios etiquetados | 8 |
| Detectados | 7 (87,5%) |
| Perdidos | 1 |
| Duplicados | 1 |
| Latencia | mín 400 ms · p50 400 ms · p95 400 ms · máx 400 ms |

## PERCLOS contra referencia

| | |
|---|---|
| Ventanas | 10 |
| Error absoluto medio | 0,020 |
| Sesgo | 0,020 |
| Error máximo | 0,020 |

## Avisos

- la tolerancia de emparejamiento es la de por omisión (±1500 ms), que el ADR 019 eligió por orden de magnitud y no está medida: el número correcto sale de la dispersión entre dos etiquetadores (`acuerdo.comparar_anotaciones`), y hasta tenerlo la tasa de detección y la de falsas alarmas dependen de una constante elegida a ojo. `sensibilidad` dice cuánto decide esa constante en este clip
- 1 evento cayó dentro de un episodio ya emparejado: eso no es falsa alarma, es histéresis que el conductor sí escucha
- 0 etiquetador(es): sin un segundo etiquetado no hay acuerdo que medir, y la referencia es la opinión de una persona
