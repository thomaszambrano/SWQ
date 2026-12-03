# ADR 014 — El sobre del evento lleva `shift_id`, no `driver_id`

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

Un caso de fatiga se le atribuye a alguien: eso es la mitad del valor del producto y también su mayor riesgo.
La identidad autenticada en la ingesta es del equipo, no de la persona (ADR 005), así que falta decidir cómo
llega la atribución. Son millones de filas, y lo que se escriba en el sobre queda escrito en todas.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| `driver_id` en cada evento | Directo de consultar | El equipo afirma identidad en cada evento sin tener cómo saberla. Un turno mal marcado obliga a reescribir el histórico, y el dato personal queda en millones de filas |
| Reconocimiento facial por evento | No depende de que alguien marque turno | Mete el MVP de lleno en dato biométrico sensible, con el peso legal que eso trae, y por una ganancia operativa pequeña |
| **`shift_id`: el conductor es atributo del turno** | El dato personal vive en una tabla. Una corrección es un `UPDATE` | Depende de que el turno se abra, y a veces no se va a abrir |

## Decisión

El sobre lleva `shift_id`. El conductor se identifica en el equipo al abrir turno y queda como atributo del
turno, no de cada evento. La consola permite corregir a quién corresponde un turno.

## Consecuencia

Atribución auditable sin reconocimiento facial, y una corrección cuesta una fila en vez de un histórico
reescrito. El dato personal queda confinado a la tabla de turnos, que es donde se puede controlar el acceso
y aplicar retención. A cambio hay dos obligaciones nuevas: un flujo en la consola para reasignar turnos, con
rastro de quién lo cambió, y una regla explícita para los eventos que llegan **sin turno abierto** —que no
se descartan: el hecho ocurrió y el vehículo se sabe—, además de un indicador de cuántos eventos quedan sin
atribuir, porque si nadie lo mira esa cifra crece sola.
