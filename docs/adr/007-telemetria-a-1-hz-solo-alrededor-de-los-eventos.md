# ADR 007 — Telemetría a 1 Hz solo alrededor de los eventos

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

Para explicar un caso hace falta el detalle de los segundos alrededor del hecho: velocidad, PERCLOS, pose,
confianza. Para operar la flota no hace falta nada de eso el resto del turno. Con 200 vehículos y 10 horas
de operación, subir 1 Hz continuo son 7,2 millones de filas al día. Las ventanas alrededor de los eventos
son 1,4 millones.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| 1 Hz continuo, siempre | No hay que decidir nada en el equipo. Cualquier análisis futuro es posible | Cinco veces el volumen para datos que nadie va a mirar, y una base que hay que operar por eso |
| Solo agregados por turno | Barato | Un caso sin sus segundos previos no se puede explicar ni discutir con el cliente |
| **Buffer de 1 Hz en el equipo, se sube la ventana del evento** | El detalle está donde importa, al costo de un quinto | El equipo decide qué vale la pena guardar, y un error en esa decisión pierde datos sin avisar |

## Decisión

El equipo mantiene un buffer circular de telemetría cruda a 1 Hz, con tope de tamaño y retención por días.
Al servidor sube la ventana alrededor de cada evento, y agregados el resto del tiempo. Si el outbox se llena,
se descarta primero la telemetría y **nunca** los eventos.

## Consecuencia

El tamaño de la ventana es parte del contrato del evento y no una constante escondida en el equipo: tiene que
poder cambiarse por configuración y quedar registrado en lo que se sube. Como el equipo es el que decide,
hay que medir cuántas ventanas llegan completas, porque una ventana truncada se ve igual que un turno
tranquilo. La telemetría cruda se retiene semanas en el servidor; los eventos y los casos se guardan.
