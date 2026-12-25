# ADR 031 — El barrido del reloj no pasa por el outbox, y el equipo callado no es un aviso

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 25 de diciembre de 2026

## Contexto

La migración 0001 dejó cuatro temas en el vocabulario del outbox: `event_ingested`, `sequence_gap`,
`device_silent` y `case_sla_due`. El worker del ADR 029 atiende los dos primeros. Los otros dos **nadie los
escribe**: no hay una sola línea en el repositorio que inserte una fila con esos temas, y por eso el lazo los
trata como un fallo —`TemaSinManejador`— en vez de publicarlos. Son vocabulario muerto, y lo que esconden es
una pregunta que todavía no se había contestado: qué hace el servidor con el paso del tiempo.

Los dos primeros temas los dispara una transacción. Alguien escribe un evento y, en el mismo `commit`, escribe
el aviso; el outbox existe justamente para que esas dos cosas no se puedan separar. Los otros dos no tienen
transacción que los dispare. Que un caso venza su plazo no es algo que alguien **haga**: es algo que deja de
pasar. A las 10:05 nadie escribe nada, nadie abre una conexión, y sin embargo el caso crítico abierto a las
10:00 ya está vencido. No hay quien encole el aviso, porque el hecho no tiene autor.

Eso deja dos huecos abiertos de verdad, y son distintos entre sí:

1. **Un caso que nadie atendió se queda abierto para siempre.** El plazo se calcula al abrirlo (ADR 030) y
   después nadie mira el reloj. La cola de la consola crece con casos de hace tres días por los que ya no
   tiene sentido llamar a nadie, y el `auto_closed` del enum de estados —«cerrado por vencimiento, no por
   alguien», con su `expired` en los códigos de resolución y su `auto_closed` en las acciones de la
   auditoría— no lo escribe nadie. El vocabulario del cierre por vencimiento está completo desde la primera
   migración y sin un solo productor.
2. **Un equipo que deja de hablar no genera nada**, y no puede generarlo: un equipo apagado no anuncia que se
   apagó. Es el mismo razonamiento del ADR 013 para no tener un evento `device_offline` en el contrato, un
   nivel más arriba.

## Opciones consideradas

| Opción | A favor | En contra |
| --- | --- | --- |
| **Un barrido en el mismo proceso del worker, con su propio intervalo, y los dos temas fuera del vocabulario** | Un solo proceso que desplegar y vigilar; el barrido hace lo único que una consulta no puede hacer —cambiar de estado exactamente una vez—; el vocabulario deja de prometer productores que no existen | El lazo deja de ser «una fila, un efecto»: hay dos relojes adentro del mismo proceso |
| `pg_cron` o un `cron` del sistema que inserte las filas al outbox | Deja el worker como está, con un solo camino de entrada | Mueve la regla a un lugar que no está en el repositorio ni en las pruebas; `pg_cron` además es una extensión que no todo Postgres administrado trae, y la regla del SLA pasaría a vivir en SQL suelto fuera de `reglas.py` |
| Un trigger en `cases` que encole el vencimiento | Transaccional, sin procesos nuevos | Un trigger no se dispara con el paso del tiempo. Tendría que encolar al **abrir** el caso un aviso con fecha futura, y entonces el outbox sería una cola de tareas programadas: otra cosa, con otra forma |
| Que la consola lo resuelva al mostrar la cola (`where sla_due_at < now()`) | Cero código de servidor | Para **mostrar** alcanza, y de hecho así se muestra. Pero mostrar no cierra nada, y el caso abandonado sigue abierto; además nada quedaría escrito, así que «cuántos casos se vencieron el mes pasado» dejaría de ser una consulta |
| Un proceso aparte sólo del barrido | Separa los dos relojes | Dos despliegues, dos configuraciones y dos lugares donde mirar, para una consulta cada minuto |

Y para el equipo callado, aparte:

| Opción | A favor | En contra |
| --- | --- | --- |
| **No producir nada: el silencio se consulta sobre `device_health.last_seen_at`** | Es la verdad disponible: el servidor no puede distinguir «apagado» de «sin red», y la ingesta ya mantiene `last_seen_at` con la hora del servidor | No hay nada escrito que diga «este equipo estuvo callado tres horas»; hay que mirarlo en el momento |
| Cerrar el turno del equipo callado | El turno abandonado deja de contar como «en ruta» | Pelea de frente con el ADR 020. Un equipo sin red guarda sus eventos y los entrega al reconectar —la prueba de modo avión son dos horas— así que cerrar el turno a los treinta minutos es cerrar un turno que sigue vivo, con un `ended_at` en la mitad del turno real, y los eventos que llegan después quedan colgando de un turno cerrado |
| Abrir un caso dirigido al taller | El silencio es trabajo de alguien | `cases` no tiene columna que apunte a un equipo: el caso cuelga de un turno y un conductor. Es la misma deuda que el ADR 030 dejó anotada, y resolverla es una decisión de esquema, no de barrido |

## Decisión

**El barrido es una segunda pasada del mismo proceso, con su propio intervalo, y hace una sola cosa: cerrar
por vencimiento los casos que nadie atendió.** `device_silent` y `case_sla_due` salen del vocabulario del
outbox —del enum y de la restricción de la tabla, en la migración 0005—, porque un tema que nadie puede
escribir no es un tema: es una intención.

La regla del cierre vive en `worker/reglas.py` junto a la de agrupación, como un valor (`ReglaDelBarrido`), y
cierra un caso sólo si se cumplen las cuatro condiciones a la vez:

- está `open` —ni asignado, ni con acuse, ni resuelto—,
- nadie lo tomó nunca: `assigned_to` y `acknowledged_at` siguen nulos,
- tiene plazo (`sla_due_at` no nulo: un caso sin plazo no vence), y
- el plazo venció hace más de `tope_de_abandono`, que arranca en **12 horas**.

Doce horas y no una: el caso tiene que haber pasado por un cambio de turno entero sin que nadie lo mirara. Un
caso vencido hace diez minutos no está abandonado, está tarde, y eso lo muestra la cola. Lo que se cierra es
lo que ya nadie va a atender: llamar a un conductor por un cabeceo de anteayer no es atender nada, y dejarlo
en la cola hace que el despachador deje de leerla, que es el síntoma del ADR 001 por otra puerta.

El cierre queda `state = 'auto_closed'`, `resolution_code = 'expired'`, y una fila `auto_closed` en la
auditoría. **No se cuenta como resuelto a propósito:** un caso que se cerró solo es una falla operativa y el
enum ya lo separaba; esta es la decisión que hace que esa separación signifique algo.

Y la parte que no es obvia: **el permiso se le da a la operación, no a la columna.** El worker no tiene
—ni va a tener— `update (resolved_at, state, resolution_code) on cases`: con esos tres grants podría escribir
`resolved` y `confirmed_true` sobre cualquier caso, que es exactamente lo que el ADR 024 le quita. Postgres no
sabe restringir **valores** con un `grant`, pero sí sabe adjuntar el privilegio a una función: la migración
crea `swq_cerrar_caso_por_vencimiento(uuid, timestamptz)` con `security definer`, le da `execute` sólo al
worker, y se lo quita a `public` —que lo tiene por omisión, y es el error clásico de esta herramienta—. El
cuerpo es la restricción: una sola sentencia, sin SQL dinámico, con las cuatro condiciones adentro del `where`
y el `search_path` clavado. El worker puede cerrar por vencimiento y no puede expresar ninguna otra cosa, y
`update cases set resolved_at = now()` le sigue respondiendo `permission denied`.

Las condiciones van adentro de la función y no sólo en la consulta que elige candidatos, así que dos workers
corriendo a la vez no cierran dos veces: el segundo `update` no encuentra fila y la función devuelve `false`.

## Consecuencia

Lo que se gana: la cola de la consola deja de crecer sin techo; el cierre por vencimiento queda contado y
fechado en la auditoría, así que «cuántos casos nadie atendió este mes» es una consulta; y el lazo tiene por
fin un único tipo de fila que no sabe manejar —ninguno—, de modo que `TemaSinManejador` pasa de ser el estado
normal de dos temas a ser lo que debía ser: la red para un tema que alguien agregue antes de escribir su
manejador.

Lo que cuesta: el proceso del worker tiene dos relojes adentro, y el barrido corre aunque no haya nada
pendiente en el outbox. Es una consulta por el índice `ix_cases_abiertos` cada minuto; si algún día pesa, el
barrido es lo más fácil de mover a su propio proceso, porque ya está en su propio módulo y no comparte estado
con el lazo.

Lo que queda abierto, dicho para que no se olvide:

- **El equipo callado no produce nada todavía.** Se ve en `device_health.last_seen_at`, que la ingesta
  mantiene con la hora del servidor, y la vista de salud de flota lo va a mostrar con un `where`. El día que
  haya que cerrar turnos abandonados, antes hay que decidir qué pasa cuando el equipo reaparece: el cierre por
  silencio es una **conjetura**, y una conjetura que el equipo desmiente entregando dos horas de outbox tiene
  que poder deshacerse. Esa es la decisión que falta, no el barrido.
- **Un turno abierto para siempre sigue abierto.** Es la consecuencia de lo anterior.
- **Las notificaciones no existen.** El día que haya a quién avisarle, ahí sí hace falta un tema del outbox
  —«avisarle a Ana de este caso, exactamente una vez»— porque eso sí lo dispara una transacción: la del
  cierre o la de la apertura. Se agrega entonces, con su manejador, y no antes.
