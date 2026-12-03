# ADR 010 — HTTPS por lotes ahora, MQTT cuando haya volumen

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

El equipo va en una cabina que pasa horas sin señal y luego recupera red de golpe. Hay que elegir el
transporte de subida y decidir si hace falta un canal del servidor al equipo desde la v1.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| **HTTPS por lotes sobre HTTP/2** | Simple, depurable con `curl`, atraviesa cualquier red, reusa el backend que ya existe | Sin canal de bajada; hay que sondear o usar push |
| MQTT sobre TLS con autenticación mutua | Hecho para esto: bidireccional, tolera redes malas, barato en bytes | Un broker más que operar, autorización por tópico, y una pieza nueva que hay que aprender |
| gRPC bidireccional | Tipado fuerte, streaming | Peor en redes móviles inestables y más difícil de inspeccionar |

## Decisión

HTTPS por lotes para la v1, con el canal de bajada por FCM para comandos y configuración. MQTT entra cuando
haya volumen o haga falta mandar comandos en vivo. El motivo es de riesgo y no de rendimiento: **no se
aprende un broker y un detector al mismo tiempo**.

## Consecuencia

El contrato de ingesta se diseña para que el cambio a MQTT después no toque el modelo de datos: eventos
idempotentes con UUIDv7, secuencia monótona por equipo y entrega al menos una vez son propiedades del
contrato, no del transporte. Mientras no haya MQTT, los comandos al equipo llegan por FCM y por lo tanto
con la latencia y la fiabilidad de FCM, que hay que medir antes de prometer nada en vivo. Si entra el
broker, mTLS por equipo se vuelve rentable (ADR 005).
