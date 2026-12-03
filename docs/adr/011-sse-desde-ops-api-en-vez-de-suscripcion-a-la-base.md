# ADR 011 — Tiempo real por SSE desde ops-api, no por suscripción a la base

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

La cola de casos tiene que moverse sola en la pantalla del operador: un caso nuevo, un SLA que vence, un
equipo que se calló. El sistema anterior usaba Postgres Realtime de Supabase, con el navegador suscrito a la
base.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Sondeo cada pocos segundos | Lo más simple que existe | Latencia visible, y carga constante que no baja cuando no pasa nada |
| Suscripción a la base (Postgres Realtime) | Cero código de servidor | La autorización vive en policies evaluadas por suscriptor, acopla el cliente al esquema y obliga a `REPLICA IDENTITY FULL` en tablas calientes |
| **SSE desde ops-api** | La autorización está en el servicio, donde se puede probar. El cliente no conoce el esquema | Una conexión abierta por operador que el servicio tiene que sostener |
| WebSocket | Bidireccional | No hace falta: el operador actúa por HTTP normal. Más complejidad en balanceadores y proxies |

## Decisión

El tiempo real a la consola va por SSE desde `ops-api`. El cliente recibe eventos de dominio ya
autorizados —"este caso cambió", "este equipo está callado"—, no filas de una tabla.

## Consecuencia

La autorización queda en el servicio y tiene pruebas, en vez de en policies de SQL que nadie prueba. El
esquema de la base se puede cambiar sin romper la consola. El costo es una conexión por operador, que a la
escala real de una consola de despacho —decenas, no miles— no es un problema; si algún día lo fuera, el
cambio es del transporte y no del contrato. WebSocket se reconsidera solo si aparece una necesidad
bidireccional real.
