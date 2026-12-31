# ADR 035 — El caso cambia de estado por una función, no por un update

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 27 de diciembre de 2026

## Contexto

El caso tiene estados desde la primera migración —`open`, `assigned`, `acknowledged`, `resolved`, `closed`,
`auto_closed`— y hasta hoy nadie los movía. El worker abre y escala; el barrido cierra por vencimiento
([ADR 031](031-el-barrido-del-reloj-no-pasa-por-el-outbox.md)); la consola lee. Lo que falta es el centro del
producto: **tomar un caso, acusar que se está atendiendo, resolverlo con un motivo y cerrarlo.** El
[ADR 001](001-el-caso-es-la-unidad-del-producto.md) dice que el caso es la unidad del producto, y un caso sin
transiciones es una alerta con más columnas.

El criterio de salida de la fase 3 en `PLAN.md` dice dos cosas concretas: **un caso no se puede cerrar sin
motivo, ni quedar asignado a dos personas.** Las dos son restricciones, no funcionalidades, y la pregunta de
este ADR es dónde viven.

Hoy la consola tiene `update` sobre nueve columnas de `cases` —`state`, `assigned_to`, `resolved_at`,
`resolution_code` y las demás— e `insert` sobre `case_activities`. Con eso, una máquina de estados escrita en
Python es una convención: cualquier `update cases set state = 'closed'` la salta, y nada obliga a que la fila
de auditoría se escriba. Peor: con `insert` sobre `case_activities`, la consola puede escribir una línea de
auditoría que no corresponde a ningún cambio. Una auditoría que se puede escribir a mano no es auditoría, y es
exactamente el problema que el [ADR 024](024-la-base-impone-la-procedencia-no-el-codigo.md) resolvió para los
eventos: la procedencia no se sostiene con una columna si cualquiera puede llenarla.

Y hay una carrera concreta, que es la que convierte «asignado a dos personas» en algo más que una frase. Dos
despachadoras miran la misma cola y hacen clic en *tomar* sobre el mismo caso con cien milisegundos de
diferencia. Con dos `update cases set assigned_to = ...` gana el último, el primero recibe un 200, y durante
los siguientes veinte minutos hay una persona trabajando un caso que la pantalla le dice que es suyo y que la
base dice que es de otra. No se pierde el caso: se pierde el tiempo de alguien, y se duplica una llamada al
mismo conductor.

## Opciones consideradas

**La máquina de estados en Python, con los `update` que ya hay.** Es lo barato: un diccionario de transiciones
válidas, un `if` por regla y los `update` dentro de la misma transacción que la fila de auditoría. Funciona
mientras el único que escribe sea este código. Lo que no resuelve es qué pasa cuando no lo es: un script de
mantenimiento, una consola de administración futura, o `ops-api` comprometido. El permiso sigue estando, y un
permiso que está es un permiso que algún día se usa. Descartada por la misma razón por la que el ADR 024 no
dejó la procedencia en manos del código.

**Triggers en `cases` que validen la transición.** Postgres sabe rechazar un `update` que vaya de `open` a
`closed`, y un trigger no se salta. Resuelve la mitad del problema —las transiciones imposibles— y no resuelve
la otra: no obliga a que haya una fila de auditoría con un actor, porque el trigger no sabe quién pidió el
cambio. Se le podría pasar el actor por una variable de sesión (`set local swq.actor = ...`), y ahí la cosa se
vuelve frágil de la peor manera: el actor viaja por un canal que no es un parámetro, y un `set local` olvidado
produce una auditoría con actor nulo, que es indistinguible de una acción del sistema. Descartada.

**Dejarle a la consola el `update` y exigir la auditoría con un trigger que la escriba solo.** Un trigger
`after update on cases` puede insertar la fila de `case_activities` derivándola del `OLD` y el `NEW`. Es
tentador porque la auditoría deja de depender de que alguien se acuerde. Pero vuelve a chocar con el actor
—que el trigger no tiene— y además no restringe **valores**: el `update` que cierra un caso sin motivo sigue
siendo legal, y el trigger lo auditaría obedientemente. Auditar bien algo que no debió pasar no es la meta.

**Bloqueo optimista con una columna `version`.** Resuelve la carrera de las dos despachadoras sin funciones:
cada `update` lleva `where version = :vista` y el segundo no encuentra fila. Es la solución correcta a ese
problema y no toca ninguno de los otros dos —ni los valores, ni la auditoría, ni el actor—, así que sería una
pieza más y no un reemplazo. La parte que hace falta se consigue gratis dentro de la función, con un `select
... for update` y una comparación contra el dueño que la pantalla creía: no hace falta una columna nueva para
decir «tomalo sólo si sigue libre».

## Decisión

**Cada transición del caso es una función `security definer`, y la consola pierde el `update` sobre `cases` y
el `insert` sobre `case_activities`.** Es la forma del ADR 031 —el privilegio pegado a una operación y no a una
columna— aplicada a las seis cosas que una persona puede hacerle a un caso:

| Función | De | A | Qué exige |
|---|---|---|---|
| `swq_asignar_caso` | `open`, `assigned` | `assigned` | Que el dueño actual sea exactamente el que la pantalla vio |
| `swq_soltar_caso` | `assigned`, `acknowledged` | `open` | Nada: cualquiera puede devolver un caso a la cola, y queda escrito quién |
| `swq_acusar_caso` | `assigned` | `acknowledged` | Que lo acuse quien lo tiene |
| `swq_resolver_caso` | `open`, `assigned`, `acknowledged` | `resolved` | Un código de resolución, y que no sea `expired` |
| `swq_cerrar_caso` | `resolved` | `closed` | Nada más: el motivo ya está puesto |
| `swq_anotar_caso` | cualquiera | el mismo | Una nota no vacía |

Las seis escriben su fila de `case_activities` en la misma transacción y con el actor que recibieron, y las
seis corren con el `search_path` fijo, con `execute` revocado a `public` y concedido sólo a `swq_console`, que
son las cuatro precauciones que el ADR 031 dejó anotadas para esta herramienta.

Seis decisiones que no se ven en la tabla:

1. **Un caso se toma, no se roba, y eso es un `select ... for update`.** `swq_asignar_caso` recibe a quién
   estaba asignado según la pantalla y se niega si la base dice otra cosa. El bloqueo de fila hace que dos
   clics simultáneos se serialicen: el primero asigna, el segundo lee el valor ya escrito, no coincide con lo
   que esperaba, y devuelve `otro-dueno` en vez de un 200 mentiroso. La pantalla se refresca y la despachadora
   ve que el caso ya tiene dueño, que es la verdad.
2. **Quitarle el caso a alguien exige nombrarlo, y soltar el de otro lo puede hacer cualquiera.**
   Reasignar sin nombrar al dueño actual es el 409 de arriba, así que no hay forma de quitárselo a
   nadie sin haberlo visto. Y soltar no pide ser el dueño: no hay roles todavía
   ([ADR 034](034-el-operador-es-una-fila-y-la-sesion-un-token-opaco.md)), así que cualquier operador puede
   soltar el caso de otro. Eso no es un descuido: sin supervisores no hay a quién pedirle permiso, y la
   alternativa —que sólo el dueño pueda soltar— deja los casos de quien se fue a su casa atrapados hasta que
   los cierre el barrido. Lo que se elige es que la operación sea **visible**: dos filas de auditoría con
   nombre y hora en vez de un `assigned_to` que cambió solo.
3. **Soltar no borra el acuse.** Un caso que se acusó y se devolvió a la cola vuelve a `open` con su
   `acknowledged_at` intacto, porque alguien sí llamó y borrar eso sería reescribir historia. Tiene una
   consecuencia buena y deliberada: el barrido del ADR 031 sólo cierra casos con `acknowledged_at is null`,
   así que un caso atendido y devuelto no se cierra solo como si nadie lo hubiera mirado.
4. **Resolver sin tomar asigna.** Una falsa alarma evidente no merece dos clics, así que
   `swq_resolver_caso` acepta un caso `open` y le pone como dueño al que lo resolvió. Lo que no acepta es
   resolver un caso que tiene otro dueño. Así `assigned_to` termina siendo siempre quien lo resolvió, que es
   la pregunta que alguien va a hacerle a la tabla.
5. **«No se puede cerrar sin motivo» no es una validación: es el grafo.** `closed` sólo se alcanza desde
   `resolved`, y a `resolved` no se llega sin `resolution_code`. No hay un `if` que lo compruebe en ningún
   lado, y por eso no hay dónde olvidarlo. El código `expired` se rechaza explícitamente porque es el que
   escribe el barrido: un cierre humano que dijera «venció» sería un cierre humano disfrazado de abandono.
6. **El actor se verifica, aunque la sesión ya lo haya hecho.** Las seis funciones se niegan si el actor no
   existe o está revocado. La sesión ya lo garantiza y la llave foránea atrapa al que no existe, pero la
   función es el límite de confianza: si `ops-api` está comprometido, lo único que lo separa de escribir
   auditoría con el nombre de cualquiera es lo que la función compruebe.

**Lo que devuelven es texto y no un booleano.** El ADR 031 devolvía `true`/`false` porque había una sola razón
posible para el `false`. Acá hay cinco —el caso no existe, el estado no lo permite, lo tiene otro, el operador
no sirve, el código no sirve— y la consola tiene que distinguir un 404 de un 409 de un 422. Cada función
devuelve uno de esos códigos; Python los traduce a `problem+json` y **ninguna devolución se ignora**, porque
el envoltorio levanta una excepción con todo lo que no sea `ok`.

**La URL va en español y el JSON en inglés**, como el resto de `ops-api`: `POST /v1/casos/{caso}/asignacion`,
`DELETE /v1/casos/{caso}/asignacion`, `POST /v1/casos/{caso}/acuse`, `/resolucion`, `/cierre` y `/notas`. Cada
una devuelve el caso completo, con su evidencia y su auditoría: la acción que sigue a tomar un caso es mirarlo,
y una segunda petición para eso es un viaje de ida y vuelta que no hace falta.

## Consecuencia

La consola queda con `select` y nada más sobre `cases`, `case_events` y `case_activities`, y pierde también la
secuencia de la auditoría, que ya no usa. Si mañana alguien se lleva las credenciales de `swq_console`, lo peor
que puede hacerle a un caso es lo que puede hacerle un operador: moverlo por el grafo dejando su nombre en cada
paso. No puede cerrarlo sin motivo, no puede inventar una línea de auditoría, y no puede fabricar evidencia,
que eso ya se lo impedía el ADR 024.

El precio es que **cada regla nueva del ciclo de vida es una migración.** Cambiar «quién puede soltar un caso»
deja de ser un `if` y pasa a ser un `create or replace function` con su `downgrade`. Es caro a propósito: lo
que se compra es que la regla no se pueda saltar, y lo que se paga es no poder cambiarla en caliente. Para las
reglas que sí cambian seguido —los plazos del SLA, la ventana de agrupación— el lugar sigue siendo el worker,
que es código.

El segundo precio es que la lógica del caso queda partida en dos lenguajes: el grafo en plpgsql y la forma de
la petición en Python. Alguien que lea `ops_api/transiciones.py` no ve las reglas, ve los nombres de las
funciones. Lo que lo sostiene es la prueba: cada transición prohibida se intenta contra la base de verdad
—incluida una que corre dos asignaciones simultáneas en dos transacciones abiertas a la vez— y el permiso
revocado se verifica conectándose como `swq_console` e intentando el `update` a mano.

Lo que sigue faltando es **autorización**: cualquier operador puede hacerle cualquiera de las seis cosas a
cualquier caso. Eso no cambia con este ADR y no hay cómo arreglarlo todavía, porque no hay un segundo tipo de
persona. El día que lo haya, el lugar donde va la regla ya está elegido: el cuerpo de estas seis funciones.
