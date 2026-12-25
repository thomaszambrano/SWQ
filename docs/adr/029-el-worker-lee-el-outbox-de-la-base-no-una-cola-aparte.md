# ADR 029 — El worker lee el outbox de la base con `skip locked`, no una cola aparte

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 9 de diciembre de 2026

## Contexto

`ARQUITECTURA.md` §4.3 recomendó «un worker (ARQ o Celery con Redis)» y, dos secciones más abajo, «patrón
outbox en la base para publicar al worker, de modo que un evento aceptado no se pierda si el worker está
caído». Las dos cosas están escritas como si fueran complementarias. Al construir la ingesta quedó claro que
no lo son del todo: el outbox ya está hecho, ya es transaccional y ya es una cola.

La tabla `outbox` se escribe **en la misma transacción que aceptó el evento**. Eso es lo que hace que no haya
ventana de pérdida: o el evento y su aviso entran juntos, o no entra ninguno. Si encima de eso hubiera un
Redis, alguien tendría que mover filas de la tabla a la cola, y ese alguien es un proceso que puede morir
entre el `commit` de la base y el `LPUSH`. El modo de falla que el outbox existe para eliminar reaparecería
un nivel más arriba, con la diferencia de que ahora hay dos lugares donde buscarlo.

El volumen tampoco pide una cola dedicada. La cuenta de §4.3: doscientos vehículos a una posición cada cinco
segundos son cuarenta peticiones por segundo, y los avisos del outbox son una fila por **evento aceptado**, no
por muestra de telemetría. Un piloto de veinte vehículos produce del orden de miles de filas al día. Un
`select ... for update skip locked limit 1` sobre un índice parcial de filas pendientes resuelve eso sin
transpirar.

Lo que sí hay que decidir, y no es obvio, es qué pasa cuando un aviso no se puede procesar. Un `event_ingested`
cuyo manejador levanta una excepción no puede quedar marcado como publicado —se perdería el caso que ese
evento tenía que abrir— ni puede detener la pasada entera —una fila mala bloquearía todo lo que viene
detrás, que es el error del lote atómico que el ADR 028 ya descartó una capa más abajo—.

## Opciones consideradas

| Opción | A favor | En contra |
| --- | --- | --- |
| **Leer la tabla `outbox` con `for update skip locked`, una transacción por fila** | Una sola fuente de verdad; cero infraestructura nueva; el reclamo y el efecto van en la misma transacción, así que un worker que muere a mitad no deja nada a medias | Sondeo en vez de empuje: un aviso espera hasta el intervalo siguiente; hay que escribir el lazo a mano |
| Celery o ARQ con Redis, alimentados desde el outbox | Reintentos, programación y concurrencia ya escritos; es lo que recomendaba `ARQUITECTURA.md` | Un segundo almacén con su propia durabilidad; alguien tiene que mover filas de la base a Redis y ese alguien puede morir en el medio; dos lugares donde mirar cuando algo no se procesó |
| `LISTEN`/`NOTIFY` de Postgres en vez de sondeo | Latencia casi cero, sin infraestructura nueva | `NOTIFY` no es durable: un worker desconectado se pierde los avisos de ese rato y hay que barrer la tabla igual, así que el sondeo hay que escribirlo de todos modos |
| Un cron que corra un comando cada minuto | Nada que mantener vivo | Un minuto de latencia fija para abrir un caso crítico; sin control de concurrencia entre dos corridas que se solapan |

## Decisión

El worker **lee la tabla `outbox`**. No hay Redis, ni Celery, ni ARQ.

El lazo es así, y cada pieza está donde está por una razón:

1. **Una fila por transacción.** `select ... where published_at is null and id > :desde order by id limit 1
   for update skip locked`. `skip locked` es lo que permite correr dos réplicas del worker sin que se peleen
   por la misma fila y sin un `advisory lock` global; `limit 1` es lo que hace que una fila lenta no retrase
   a las demás.
2. **El efecto y la marca van juntos.** El caso se abre y la fila se marca publicada en la misma transacción.
   Un worker que muere en el medio no deja un caso sin marcar ni una marca sin caso: la transacción se
   deshace y la fila vuelve a estar pendiente.
3. **El manejador corre dentro de un `savepoint`.** Si levanta, se deshace su trabajo, se sube `attempts` y la
   fila **se queda pendiente**. No se publica: un aviso que no se procesó no puede verse igual que uno que sí.
4. **Un cursor `id > :desde` dentro de la pasada.** Sin él, una fila que falla se vuelve a elegir
   inmediatamente y el worker se queda dando vueltas sobre ella sin avanzar. Con él, la pasada la deja atrás y
   la reintenta en la pasada siguiente.
5. **Un tema sin manejador es un fallo, no un éxito.** `device_silent` y `case_sla_due` todavía no tienen
   quién los atienda. Sus filas suben `attempts` y no se publican, así que se ven en la tabla en vez de
   desaparecer. El día que se escriba el manejador, lo acumulado se procesa.

> **Actualizado por el [ADR 031](031-el-barrido-del-reloj-no-pasa-por-el-outbox.md), 25 de diciembre de 2026.**
> Nadie escribió nunca esos dos temas, y la razón resultó ser estructural: a los dos los dispara el paso del
> tiempo y no una transacción, así que no hay quién los encole. Salieron del vocabulario, y lo que hacía falta
> ahí era un barrido periódico —`worker/barrido.py`— en vez de una fila. El punto 5 sigue en pie como regla: el
> vocabulario tiene hoy dos temas y los dos tienen manejador, y `TemaSinManejador` queda como la red para el
> día que alguien agregue un tema antes de escribir el suyo.

El orden es por `id`, que es la secuencia de inserción, y no por `created_at`: dos filas de la misma
transacción tienen el mismo `created_at` al microsegundo y el orden quedaría indefinido.

## Consecuencia

Hay sondeo, y por lo tanto latencia: un caso se abre hasta un intervalo después de que el evento se aceptó.
Con el intervalo en segundos eso es invisible para el despachador, y es el precio de no tener un segundo
almacén. Si algún día hace falta bajarlo, `LISTEN`/`NOTIFY` entra **encima** de este lazo como un despertador,
sin reemplazarlo: el barrido de la tabla sigue siendo lo que garantiza que nada se quede.

«Cuántos avisos están sin procesar y desde cuándo» es una consulta a una tabla, no una pregunta para un panel
de Redis. `attempts` queda como lo que es: un contador visible de cuántas veces se intentó. Una fila con
`attempts` alto y `published_at` nulo es un manejador roto, y se ve sin instrumentar nada.

Dos réplicas del worker se pueden correr sin coordinación. No es escalabilidad por ahora —una sobra— sino
despliegue: durante un despliegue rodante hay dos procesos vivos un rato, y con `skip locked` eso no duplica
ningún caso.

El worker necesita su propio rol de Postgres (`swq_worker`) con sus propios permisos por columna, porque hace
exactamente lo que ni la ingesta ni la consola pueden hacer: escribir casos a partir de evidencia que no
puede modificar, y resolver `shifts.driver_ref` a `driver_id`, que es la columna que el ADR 024 le prohíbe a
la ingesta.
