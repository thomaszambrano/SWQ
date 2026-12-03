# ADR 008 — El arnés de validación se construye antes que el detector

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

El detector anterior nunca se midió contra nada. No había conjunto de prueba, ni métrica, ni línea base, así
que cada ajuste de umbrales para bajar falsos positivos era a ciegas: se cambiaba un número, alguien decía
que se sentía mejor, y nadie podía mostrar si había empeorado la detección de lo que sí importaba.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Construir el detector y medirlo después | Se ve avance desde la primera semana | Medir después nunca pasa: cuando ya hay algo que funciona "más o menos", poner el arnés solo puede traer malas noticias |
| Comprar un SDK comercial y usarlo de verdad | Robustez ya validada | Caja negra sobre la señal cruda, y el núcleo del producto queda en un tercero |
| **Arnés primero: conjunto de oro, métricas y línea base** | Toda mejora después es comparable contra un número anterior | Una fase entera sin nada visible que mostrar |

## Decisión

La fase 1 es el arnés: conjunto de oro etiquetado, métricas con definición, línea base con la heurística
geométrica y un corredor que produzca el mismo reporte en cada corrida. El detector entra en la fase 2 y se
tiene que comparar contra esa línea base. Un SDK comercial se evalúa en paralelo como **referencia de
calidad**, no como motor.

## Consecuencia

La fase 1 no produce producto, y ese es el costo que ya aceptamos. El arnés es infraestructura de software y
no depende de la cámara, así que se empieza con video de webcam o celular; pero **ningún número medido con
webcam se puede presentar como resultado en IR**, y el conjunto de oro de verdad se regraba cuando llegue el
equipo definitivo (ADR 015).
