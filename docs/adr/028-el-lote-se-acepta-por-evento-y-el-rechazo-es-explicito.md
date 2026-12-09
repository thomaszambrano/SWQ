# ADR 028 — El lote se acepta por evento, y un rechazo definitivo se dice explícito

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 9 de diciembre de 2026

## Contexto

Un equipo manda lotes, no eventos sueltos (ADR 010). El lote sale del outbox del aparato, y el contrato de
`Transporte` que fijó el ADR 020 dice cómo el outbox se vacía: **se borra lo que el servidor confirmó, y lo
que no vuelve a la cola**. Esa regla es lo que hace que la entrega sea *al menos una vez* sin perder nada
cuando se corta la red a mitad de un `POST`.

La regla tiene un borde que no se ve hasta que se escribe el endpoint. «Lo que no vuelve a la cola» supone
que todo lo que no se confirmó se puede reintentar con éxito algún día. Hay una tercera categoría que no
cumple eso: el evento **definitivamente malo**. Un firmware con un bug manda un `perclos` de `1.7`, un
`occurred_at` del año 2031, un campo que el contrato declara obligatorio y no está. Reintentar eso mil veces
da mil veces el mismo resultado.

Si el servidor lo deja afuera de la confirmación, el aparato lo vuelve a encolar, lo manda en el lote
siguiente, lo vuelve a encolar, y el outbox —que tiene tope y descarta por prioridad (ADR 020)— se llena de
un evento que nunca va a entrar, empujando afuera eventos buenos. Un bug de un campo se convierte en pérdida
de datos.

El reflejo contrario es peor: rechazar el lote entero con un `400`. Un evento malo entre cuarenta buenos
tira los cuarenta, y el aparato los reintenta todos, con el malo adentro, hasta que alguien actualice el
firmware. Un lote es un detalle de transporte; no debería ser una unidad de atomicidad.

Hay además una cuarta categoría, que ya estaba decidida y no se toca: un evento de **tipo desconocido** no
es un evento malo. Es un firmware más nuevo que el servidor, y la regla de `swq_contracts.ingest` es que se
guarde crudo, textual, en `unknown_events`. Eso se acepta.

## Opciones consideradas

| Opción | A favor | En contra |
| --- | --- | --- |
| **Aceptación por evento, con lista explícita de rechazados** | Un evento malo no arrastra a los buenos ni se reintenta para siempre; el aparato sabe exactamente qué borrar y por qué | El cuerpo de la respuesta es más que un `204`; el cliente tiene que leerlo |
| Lote atómico: todo o `400` | Simple de implementar y de razonar | Un evento malo tira el lote entero y bloquea la cola del aparato hasta que se actualice el firmware |
| Aceptar todo con `202` y filtrar en el servidor | El aparato nunca se queda trabado | El equipo cree que entregó lo que se descartó; el hueco de `seq` deja de ser evidencia de pérdida, que es para lo que existe |
| Aceptar sólo el prefijo válido del lote | Mantiene el orden estricto | El primer evento malo detiene todo lo que venga detrás, que es el modo atómico disfrazado |

## Decisión

La respuesta de `POST /v1/eventos` es `200` con un recibo que clasifica **cada evento del lote** en uno de
tres estados, y el aparato actúa según el estado:

- **`accepted`** — se guardó, o ya estaba guardado. El equipo lo borra del outbox. **Un duplicado va acá**,
  no en rechazados: la idempotencia por `event_id` es el mecanismo central de la ingesta, y si un reintento
  contestara «rechazado» por duplicado, el único lote que importa —el que se reintenta después de un corte—
  sería el que falla.
- **`rejected`** — está mal de una manera que reintentar no arregla, y viene con el `type` del ADR 026 y una
  razón legible. El equipo también lo borra, pero sabiendo que lo perdió.
- **Ausente del recibo** — no se procesó. El equipo lo vuelve a encolar, que es la regla del ADR 020 sin
  cambios.

Un evento cuyo `device_id` no coincide con el del token es `rejected`, no corregido en silencio: un equipo
que afirma ser otro se registra en el log y se le dice que no (ADR 005). Corregirlo al del token borraría la
única evidencia de que pasó.

El recibo trae además `stored` y `unknown`, que son conteos, no listas: sirven en el log del servidor y en la
consola, y no cambian lo que el aparato hace.

## Consecuencia

El outbox de un equipo con firmware con bugs se vacía igual, y la pérdida queda escrita donde se puede
contar: el `rejected` sale en el log con su `type`, así que «cuántos eventos se rechazaron esta semana y por
qué» es una consulta y no una conjetura. Un `type` que empieza a aparecer mucho es un bug de firmware
encontrado antes de que alguien lo reporte.

Los huecos de `seq` siguen siendo evidencia de pérdida y no de rechazo: un evento rechazado se guardó como
rechazado en ninguna parte, así que deja un hueco igual que uno perdido. Es el precio de no inventar una
tabla de eventos malos, y se paga sabiendo que el log distingue las dos cosas.

El cliente tiene que leer el cuerpo de la respuesta, no sólo el código. Es la razón por la que el recibo es
parte del contrato y no un detalle de implementación: cambiarlo cambia el comportamiento del firmware ya
instalado, igual que un `type` publicado (ADR 026).

Un lote con cuarenta eventos ya no es una transacción. Las escrituras siguen yendo en una sola transacción,
pero el camino lento usa un `savepoint` por fila, así que una fila que la base rechaza no arrastra a las
otras treinta y nueve.
