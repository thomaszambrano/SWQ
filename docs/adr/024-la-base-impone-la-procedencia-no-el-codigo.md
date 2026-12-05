# ADR 024 — La procedencia la impone la base: la consola no puede insertar un evento

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 4 de diciembre de 2026

## Contexto

El ADR 012 dice que ningún número del simulador cuenta como resultado de detección y que la procedencia es
obligatoria. Hasta acá eso vive en una columna del contrato y en la disciplina de quien escribe el código:
nada impide que un servicio escriba un evento con la procedencia que le convenga.

Cuando el dato llega a una base, la pregunta cambia de forma. Ya no es "qué escribe cada servicio" sino
**qué puede escribir cada servicio si lo comprometen, o si alguien se conecta con `psql` un martes.** Y hay
tres clases de escritura que, si son posibles, dejan sin sentido todo lo demás:

- **Que la consola inserte en `events`.** Una detección dejaría de ser evidencia de algo que pasó y pasaría a
  ser evidencia de que alguien con la consola abierta dijo que pasó. La procedencia no se sostiene con una
  columna si cualquiera puede llenarla.
- **Que alguien actualice un evento.** Es la forma más limpia de borrar la pista de una detección: la fila
  sigue ahí y dice otra cosa. Lo mismo con la bitácora del caso, que es lo que se le muestra a alguien
  cuando pregunta por qué se cerró.
- **Que la ingesta reasigne un turno.** `shift_start` trae `driver_ref`, lo que el equipo leyó de una tarjeta
  o de un teclado. La asignación firme de un conductor a un turno la hace la consola. Si la ingesta pudiera
  escribir `driver_id`, un equipo mal configurado reescribiría a quién pertenece un turno ajeno, y lo haría
  sobre el histórico con el que después se mide a ese conductor.

Esto importa más que en un sistema cualquiera por qué clase de dato es. Un evento de fatiga es evidencia
sobre el desempeño de una persona, y puede terminar en una conversación disciplinaria. Un sistema donde esa
evidencia es editable no es un sistema de seguridad: es un sistema de acusaciones.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Un solo rol de base de datos, dueño de todo, y la disciplina en el código | Simple; cero fricción al escribir código | Es la configuración por omisión de todo el mundo y por eso no prueba nada: cualquier bug de la consola, cualquier inyección, cualquier script de mantenimiento puede escribir un evento. La regla existe sólo mientras nadie se equivoque |
| Roles por servicio, con permisos por tabla | Separa ingesta de consola; barato | No alcanza para los dos casos que importan: `shifts` la escriben los dos servicios, en columnas distintas, y un permiso por tabla se los concede a los dos enteros |
| Permisos por tabla y por columna, más triggers de append-only sobre la evidencia | Impone lo que el ADR 012 declara, en el único lugar donde no depende de que el código se porte bien | Más partes: dos roles, una tabla de política, triggers. Y un `42501` la primera vez que alguien agrega un `on conflict do update` sin el permiso de `update` |
| Append-only con una tabla de auditoría en vez de triggers | Deja rastro de los intentos | Una auditoría de un `update` que ocurrió es peor que un `update` que no ocurre; y la tabla de auditoría también sería editable |

## Decisión

Dos roles de grupo sin login, `swq_ingest` y `swq_console`, y los servicios entran con un usuario propio al
que se le concede uno de los dos. Los usuarios y sus claves no están en ninguna migración: una clave en el
repositorio es una clave filtrada.

Lo que cada rol puede hacer está declarado en `platform/swq_platform/db/permisos.py` y aplicado por la
migración `0002`. Los tres recortes que justifican todo el mecanismo:

1. **`swq_console` no tiene `insert` en `events`.** Ni una fila.
2. **`swq_ingest` no tiene ningún permiso sobre `cases`.** No lee, no escribe. El puente entre un evento y un
   caso lo cruza el `outbox`.
3. **Dos `update` por columna.** `swq_ingest` puede escribir `shifts.ended_at` y `shifts.end_reason`, y nada
   más; `swq_console` puede escribir `shifts.driver_id`, `driver_ref` e `identification_method`, y nada más.
   En `cases`, `swq_console` puede cambiar el estado y el cierre pero no `opened_at`: cuándo ocurrió el hecho
   no es cuándo alguien lo miró, y si se pudiera editar, el tiempo de respuesta sería un número que la consola
   elige.

Encima de los permisos, dos triggers de append-only sobre `events` y `case_activities`, que rechazan todo
`update` y todo `delete`. Son redundantes con los permisos a propósito: un permiso protege de lo que hace el
servicio, no de lo que hace alguien con una sesión de superusuario. El trigger es por sentencia y no por fila,
así que un `update` cuyo `where` no encuentra nada también falla; lo prohibido es la operación, no su
resultado.

La política está escrita dos veces —en `permisos.py` y congelada dentro de la migración— por el mismo motivo
que la siembra de `event_kinds` del ADR 023, y la duplicación es el mecanismo y no un descuido: la prueba de
totalidad compara la política contra los permisos reales de una base recién migrada, así que cambiar la
política sin escribir la migración falla en CI.

Esa prueba de totalidad no verifica que lo concedido esté concedido, lo cual sería circular. Verifica que
**nada más** lo esté: recorre cada combinación de rol, tabla y acción, y un grant de sobra —agregado después
sobre una tabla nueva, o por un copiado y pegado— la hace fallar sin que nadie tenga que acordarse de
actualizarla.

## Consecuencia

Hay que conectarse como cada rol para probar los permisos, y las pruebas lo hacen: crean un usuario de login
por rol y ejecutan lo que el servicio haría y lo que no debería poder hacer. Un grant que nadie ejercita es
una suposición, y la única manera de saber si `grant update (ended_at) on shifts` dice lo que uno cree es
intentar el `update` de la otra columna.

El costo es real y conviene anotarlo donde se va a pagar: `insert ... on conflict do nothing` necesita sólo
`insert`, pero `on conflict do update` necesita además `update` sobre las columnas que toca, y
`insert ... returning` necesita `select` sobre las columnas devueltas. La ingesta tiene `select` en `events`
por esa última razón y no porque lea eventos. La primera vez que alguien agregue un `on conflict do update`
sin el permiso, Postgres va a responder un `42501` que parece un error de la consulta.

Lo que queda abierto: un servicio comprometido todavía puede insertar eventos falsos **como si fueran de un
equipo**, porque eso es exactamente lo que la ingesta hace. Esa puerta la cierra la identidad del equipo
—credencial propia por equipo, que es el paso siguiente de la fase 2—, no los permisos de la base. Lo que
estos permisos cierran es la otra puerta, la de que el evento no venga de ningún equipo.
