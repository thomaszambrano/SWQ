# ADR 003 — Backend en Python con FastAPI, no en TypeScript

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

El detector y todo el arnés de validación son Python: no hay alternativa seria para el entrenamiento ni para
las métricas. La consola es Next.js. La pregunta era si el servidor debía ir en TypeScript para quedar del
mismo lado que la consola, o en Python para quedar del mismo lado que el detector.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| TypeScript de punta a punta | Un solo lenguaje con la consola, tipos compartidos sin generar | El contrato de eventos queda escrito dos veces, porque el detector sigue en Python. Ahí es donde se cuelan los bugs |
| Ingesta en Go o Rust | Rendimiento | No hace falta: 200 vehículos a una posición cada 5 s son 40 req/s. Python aburrido sobra |
| Funciones serverless | Sin operación | Mal para colas y conexiones persistentes. No para la ingesta |
| **FastAPI: ingest-api, ops-api y un worker** | El contrato se escribe una vez, del lado del detector. El andamiaje y las pruebas ya existen | La consola tiene que consumir tipos generados en vez de importarlos |

## Decisión

El backend es Python con FastAPI, partido en tres: `ingest-api` (recibe del equipo), `ops-api` (sirve la
consola) y un `worker` con cola, que agrupa eventos en casos, calcula agregados, vence SLA y notifica. Ese
worker es la pieza que convierte eventos en casos, o sea el producto.

## Consecuencia

Pydantic queda como fuente única del contrato y la consola consume tipos generados (ADR 006). El volumen
real está medido y escrito: si algún día no alcanza, reescribir solo la ingesta es posible porque está
separada. La consola no comparte código con el servidor, y esa es la parte incómoda que ya aceptamos.
