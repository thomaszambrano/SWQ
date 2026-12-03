# ADR 009 — Métricas públicas (PERCLOS, KSS) en vez de un puntaje propio

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

El sistema anterior decidía con un puntaje inventado: sumaba puntos por segundo con los ojos cerrados,
decaía 10 por segundo y alarmaba en 70. El problema no era la fórmula, era que no existía ninguna definición
externa contra la cual calibrarla. Un puntaje así no se puede validar, no se puede explicar a un cliente que
pregunta por qué sonó, y no se puede comparar entre dos versiones del detector.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Puntaje propio de 0 a 100 | Fácil de mostrar en pantalla, se siente preciso | No es falsable. Es exactamente lo que ya falló |
| **PERCLOS como medida y KSS como objetivo de calibración** | Definición pública, PERCLOS es la referencia del sector y está reconocida por la NHTSA. KSS es el umbral que usa la regulación europea | Más difícil de producir bien, y expone que el detector puede estar equivocado |
| El puntaje de un SDK comercial | Ya validado | Caja negra: el mismo problema de no poder explicar, con un proveedor en medio |

## Decisión

El detector produce métricas con nombre y definición pública: PERCLOS en ventanas de 30 y 60 s, dinámica de
parpadeo (duración y velocidad de apertura, no la frecuencia a secas), pose de cabeza y mirada con la vía
como referencia, y ausencia de rostro y cámara obstruida como métricas de primera clase. El objetivo de
calibración es la escala KSS, porque el reglamento europeo de DDAW exige avisar en KSS 8 o más y permite
avisar en 7. No nos obliga en Colombia, pero es el único umbral con autoridad que existe y nos da una
definición de "funciona".

## Consecuencia

Podemos estar equivocados de una forma demostrable, que es el punto. Cada evento viaja con la versión del
detector y de los umbrales que lo produjeron, para que un número viejo siga siendo interpretable. Y queda
fija una separación que el sistema anterior no tenía: una cámara **observa** cierre de párpado y **infiere**
somnolencia; mezclar lo observado con lo inferido es lo que producía el puntaje infalsificable (ADR 013).
