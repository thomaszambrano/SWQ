# ADR 023 — El sobre en columnas, el payload en `jsonb`, y lo que la consola filtra en columnas generadas

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 4 de diciembre de 2026

## Contexto

El contrato v1 tiene diecisiete tipos de evento en seis familias (ADR 013) y comparten un sobre: `event_id`,
`device_id`, `seq`, `occurred_at`, `uptime_ms`, la versión del detector y la de los umbrales. Lo que no
comparten es el contenido: `prolonged_eye_closure` trae `closure_ms` y `eye`; `perclos_high` trae `perclos`,
`window_s` y `threshold`; `shift_start` trae `driver_ref` y el método de identificación; `heartbeat` no trae
casi nada. Guardarlos en una base relacional obliga a decidir dónde vive esa parte que cambia.

La decisión no es cosmética porque de ella depende la consulta que la consola va a hacer cien veces al día
—"los eventos críticos de esta flota en las últimas ocho horas, con cuánto duró cada uno"— y porque el
contrato va a crecer. El sistema anterior resolvió esto por omisión: una tabla `alerts` con las columnas que
hacían falta en ese momento y un campo de texto para el resto. Cuando apareció un tipo nuevo, el campo de
texto se volvió el lugar donde vivía la mitad de la información, y la otra mitad se copiaba a columnas que
alguien llenaba a mano en el código de ingesta. Las dos mitades se desincronizaron, y no hubo manera de
saber cuál de las dos mentía.

Hay un detalle que empuja la decisión más de lo que parece: **la consola filtra y ordena por cosas que viven
adentro del payload.** "Cierres de más de dos segundos", "PERCLOS por encima de 0,3", "eventos a más de
60 km/h". Si esas cifras no son indexables, la consola es lenta; si son columnas que la ingesta copia del
payload, son columnas que pueden desviarse del payload.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Una tabla por tipo de evento (diecisiete tablas) | Cada columna con su tipo y su restricción; nada nulo | Toda consulta de la consola es un `union all` de diecisiete ramas que hay que editar con cada tipo nuevo; y el `seq` por equipo, que es global, habría que vigilarlo entre tablas |
| Una tabla ancha con todas las columnas de todos los tipos | Todo indexable, todo tipado | Cuarenta y tantas columnas de las que cada fila usa cinco; cada tipo nuevo del contrato es una migración con `alter table` sobre la tabla más grande del sistema |
| Todo en `jsonb`, incluido el sobre | Una sola forma, nada que migrar | Se pierden las llaves foráneas y la unicidad de `event_id` y de `(device_id, seq)`, que son justamente lo que hace idempotente a la ingesta; y `device_id` dejaría de ser verificable |
| **Sobre en columnas, payload en `jsonb`, y lo que la consola filtra en columnas generadas** (elegida) | Las invariantes viven donde Postgres las puede imponer; el payload entra tal como llegó y se audita; lo que la consola filtra es indexable y no puede desviarse del payload | Las columnas generadas son específicas de Postgres, y agregar una es una migración |
| Sobre en columnas, payload en `jsonb`, y la ingesta copia a columnas normales | Igual de rápido, portable | Son dos escrituras de la misma verdad: basta un bug en la ingesta para que un cierre de 1 200 ms figure como uno de 120 con la evidencia correcta al lado. Es exactamente la falla del sistema anterior |

## Decisión

Una tabla `events`. El sobre va en columnas con sus restricciones: `event_id` es la llave primaria —es la
llave de idempotencia que pone el equipo—, `(device_id, seq)` es única, `device_id` es una llave foránea
contra `devices` y además cumple la expresión del contrato, y `(kind, family)` es una llave foránea compuesta
contra una tabla `event_kinds` sembrada con los diecisiete tipos.

El payload va completo en una columna `jsonb`, con dos restricciones: tiene que ser un objeto, y su campo
`kind` tiene que ser igual a la columna `kind`.

Las cinco cifras que la consola filtra —`duration_ms`, `confidence`, `speed_kmh`, `odometer_km`, `perclos`—
son **columnas generadas y persistidas** que leen el payload. No se pueden escribir: Postgres rechaza el
`insert` que las mencione. `duration_ms` une `closure_ms` y `duration_ms`, que son dos nombres del contrato
para la misma pregunta de la consola.

Dos cosas que esta decisión arrastra y conviene decir en voz alta:

- **`events` no está particionada**, aunque sea la tabla que más va a crecer. Postgres no permite una llave
  única que no incluya la columna de partición, y la columna de partición natural es `occurred_at`. Habría
  que elegir entre particionar por fecha y que `event_id` sea único, y la idempotencia no es negociable: sin
  ella, un reintento del equipo tras una pérdida de red se vuelve un evento de fatiga contado dos veces.
  `telemetry_samples` sí está particionada por rango, porque ahí no hay nada que deduplicar.
- **`event_kinds` es una tabla sembrada, no un `enum` de Postgres.** Un `enum` nuevo exige una migración con
  `alter type`, que no corre adentro de una transacción con otras cosas; una fila nueva es un `insert`. Y una
  tabla se puede leer: la prueba de totalidad compara los tipos de la base contra los del contrato.

La siembra de `event_kinds` está escrita con literales congelados dentro de la migración `0001`, no importada
de `swq_contracts`. Una migración tiene que producir siempre la misma base; una que lea el contrato de hoy
produce una base distinta cuando el contrato cambie, y deja de ser historia para volverse una función del
presente. El precio de congelarla es que puede quedar vieja, y lo cobra la prueba de totalidad: cuando el
contrato gane un tipo, falla, y lo que falta es una migración nueva.

## Consecuencia

Una consulta de la consola es un `select` sobre una tabla con índices sobre `(device_id, occurred_at)`,
`(shift_id, occurred_at)` y `severity`. Un tipo nuevo del contrato es una migración de dos líneas —una fila
en `event_kinds`— y ninguna columna nueva, salvo que la consola quiera filtrar por algo que ese tipo trae y
ninguno anterior tenía.

Lo que se pierde: el payload no está tipado por la base. Un `prolonged_eye_closure` con `closure_ms` en texto
entra, porque `jsonb` lo acepta. Eso lo tiene que rechazar la ingesta validando contra el contrato antes de
escribir, y lo que no valide va a `unknown_events` con su JSON crudo. La base impone la forma del sobre; el
contenido lo impone el contrato. Son dos guardas y no una, y hace falta que las dos estén.

Lo que se gana y no es obvio: una columna generada no puede mentir. Si mañana la consola muestra una duración
distinta de la del payload, el error está en la consola o en el `select`, nunca en una copia que se desvió.
Es el mismo criterio del ADR 016 con los denominadores y del ADR 012 con la procedencia: la cifra y su
evidencia no pueden ser dos escrituras separadas.
