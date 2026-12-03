# ADR 020 — Un outbox lleno descarta por clase, y nunca en silencio

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

`ARQUITECTURA.md` §4 ya decide que si el outbox del equipo se llena "se descarta primero la telemetría y
nunca los eventos". Eso resuelve el caso fácil y deja el difícil: **qué pasa cuando lo que sobra son
eventos.** Un equipo puede pasar un turno entero sin red —cabina, túnel, zona rural—, y el almacenamiento de
una tableta no es infinito; el outbox se va a llenar de eventos reales alguna vez, y en ese momento el
equipo tiene que elegir qué pierde.

La elección no es menor, porque dos de las decisiones ya tomadas dependen de ella. El ADR 016 dice que
ninguna tasa viaja sin su cobertura, y la cobertura se reconstruye desde los `monitoring_state_changed`: si
el equipo descarta la transición a `camera_blocked` y conserva la siguiente a `active`, el servidor cree que
el monitoreo estuvo activo todo el tiempo y la cobertura sale inflada — exactamente la trampa que el ADR 016
existe para cerrar. El ADR 014 dice que la identidad se afirma una vez en `shift_start`: si eso se descarta,
todos los eventos del turno quedan sin persona a quien atribuirlos.

Y hay un detalle del contrato que condiciona todo: `seq` es monótona por equipo, así que **cualquier
descarte deja un hueco visible en el servidor.** La pregunta no es si la pérdida se nota, es si el servidor
puede distinguir "el equipo descartó esto a propósito porque se llenó" de "esto se perdió en la red".

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Rechazar lo nuevo cuando está lleno (cola cerrada) | Trivial de implementar, el histórico queda intacto | Descarta justo el evento de fatiga que está pasando **ahora**, que es el que importa. Al revés de lo que el producto promete |
| Descartar lo más viejo (FIFO circular) | El evento actual siempre entra | Pierde el principio del turno, donde está `shift_start`: el resto del turno queda huérfano |
| Descartar por severidad del sobre | El campo ya existe | `severity` describe qué tan grave es el hecho para el conductor, no qué tan reconstruible es el dato. Un `monitoring_state_changed` es `info` y sin él la cobertura miente |
| **Descartar por clase de evento, de lo reconstruible a lo irrenunciable, y reportar el descarte** | Lo que se pierde es lo que se puede reconstruir de otra fuente; lo que sostiene las métricas y la atribución no se toca | Hay que mantener una tabla de clases de 17 tipos, y mantenerla es una decisión por tipo nuevo |

## Decisión

El outbox clasifica cada evento en una de tres clases y descarta en ese orden:

- **Descartable**: `heartbeat` y `odometer_sample`. El latido siguiente dice lo mismo, y el odómetro es un
  contador acumulado: la muestra que falta se reconstruye con la siguiente, que es justo por qué el ADR 016
  pidió contador y no posiciones.
- **Normal**: el ciclo de vida de la alerta (`alert_raised`, `alert_escalated`, `alert_acknowledged`,
  `alert_timeout`, `alert_delivery_failed`) y los viajes (`trip_start`, `trip_end`). Perderlos degrada el
  análisis de la respuesta del conductor, pero no falsea ninguna cifra publicada.
- **Irrenunciable**: las cuatro detecciones, `monitoring_state_changed` (sostiene la cobertura del ADR 016),
  `shift_start` y `shift_end` (sostienen la atribución del ADR 014) y `device_fault` (es cómo el servidor se
  entera de que el equipo está en problemas).

Dentro de la misma clase se descarta **lo más viejo primero**: entre dos eventos igual de irrenunciables, el
que está pasando ahora vale más que el de hace cuatro horas.

Cuando lo que llega es lo que menos vale —un latido que no cabe entre detecciones—, lo que se descarta es **el
evento que llega**, y se cuenta igual que cualquier otro. Es la misma regla leída al derecho: nunca se pierde
algo más irrenunciable para conservar algo menos.

El descarte nunca es silencioso. El outbox cuenta cuántos eventos tiró y de qué clase, el latido lo lleva en
`pending_events`, y al primer descarte el equipo encola un `device_fault` con `fault=storage_full` y el
conteo en `detail`. Ese evento es irrenunciable, así que es lo último que se perdería.

La tabla de clases es explícita, vive en un solo lugar y tiene prueba de totalidad contra `PAYLOADS` del
contrato: un tipo nuevo no compila sin decidir su clase. Es el mismo patrón que `KIND_ESPERADO` en el arnés.

## Consecuencia

El equipo puede quedarse ocho horas sin red y perder sólo latidos y muestras de odómetro, que es lo que se
quería. Cuando ni eso alcanza, lo que se pierde está ordenado por cuánto daño hace, y el servidor recibe el
`device_fault` que lo explica: un hueco en `seq` acompañado de un `storage_full` es un descarte declarado, y
un hueco sin eso es una pérdida de verdad, que es una falla distinta y se investiga distinto.

El costo es la tabla de 17 entradas y la disciplina de mantenerla. A cambio, la pregunta "¿qué pierde el
equipo cuando se llena?" tiene una respuesta que se puede leer, en vez de ser consecuencia accidental de
cómo quedó escrita la cola.

El simulador implementa esta política y la prueba llenando el outbox a propósito (ADR 012), que es el único
lugar donde el caso se puede provocar antes de tener equipo. Lo que el simulador **no** puede decidir es el
tamaño del outbox: eso sale de medir cuánto evento produce un turno real, en la fase 2.
