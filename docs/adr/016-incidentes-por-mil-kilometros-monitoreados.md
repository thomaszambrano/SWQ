# ADR 016 — Incidentes por 1.000 km monitoreados, nunca sin su cobertura

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

El MVP necesita un número que diga si el producto sirve. El conteo absoluto de eventos no dice nada: una
flota que crece siempre sube. Y hay un modo de falla específico de este producto: la forma más fácil de
"mejorar" es tapar la cámara.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Conteo absoluto de eventos | Fácil | Sube con la flota y baja cuando el equipo deja de reportar. Premia justo lo contrario de lo que queremos |
| Incidentes por 1.000 km recorridos | Normaliza por exposición | **Premia al vehículo con la cámara tapada**: los kilómetros cuentan y los eventos no |
| **Incidentes por 1.000 km monitoreados, con la cobertura al lado** | El denominador solo cuenta el tiempo en que el detector realmente estaba viendo | Dos números en vez de uno, y hay que producir el monitoreado aparte |

## Decisión

La métrica principal es **incidentes por 1.000 km monitoreados**, y no se muestra nunca sin su cobertura: el
porcentaje de kilómetros con detección activa sobre los kilómetros recorridos. El equipo reporta los dos
odómetros, acumulados a partir del GPS y enviados como contador, no como posiciones, porque reconstruir
distancia sumando posiciones en el servidor es frágil y caro.

## Consecuencia

Tapar la cámara ya no mejora la cifra: baja la cobertura, que está a la vista. Una flota con 40% de
cobertura no se puede comparar con una de 95%, y el producto tiene que decirlo en vez de dejar que alguien
compare dos números que no son comparables. Esto obliga a que cámara obstruida y ausencia de rostro sean
eventos de primera clase y no estados silenciosos (ADR 013), y a que el equipo distinga "no vi nada" de "no
estaba viendo", que es la distinción que el sistema anterior no hacía.

## Addendum del 3 de diciembre de 2026: dos coberturas, no una

Al construir el arnés (ADR 008) apareció un caso que la decisión de arriba no distingue. La cobertura
estricta cuenta sólo el tiempo en estado `active`, y eso deja fuera dos cosas muy distintas: la cámara
tapada, donde el detector no ve nada, y el clip nocturno con poca luz o poca confianza, donde el detector sí
ve y desconfía de lo que ve. Las dos salen con la misma cobertura baja, y la pregunta que siguen —hay que
mejorar el detector o limpiar el vidrio— no se puede responder con ese número.

El arnés reporta ahora **dos** coberturas: la estricta (`active`) y una laxa que suma `low_light` y
`low_confidence`. Las tasas se siguen dividiendo por el tiempo **estricto**, sin excepción: la laxa es
diagnóstico, no denominador. Si la estricta es baja y la laxa alta, el clip es difícil; si las dos son
bajas, el monitoreo no estaba funcionando. Admitir la laxa como denominador reabriría exactamente la trampa
que cerró la decisión original, así que la separación entre "se reporta" y "divide" es la parte que no se
puede relajar.
