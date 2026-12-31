# Estado

Se actualiza al final de cada sesión de trabajo. Quien llegue nuevo lee esto primero.

---

## Última actualización: 31 de diciembre de 2026

### Dónde vamos

**Fase 0 del plan** (cimientos). **0.3, 0.4 y 0.5 están hechas:** el contrato de eventos existe y los tres
lenguajes compilan contra él leyendo el mismo corpus; las decisiones quedaron registradas en `docs/adr/`; y
el hardware está investigado y elegido sobre papel en `docs/HARDWARE.md`. Queda **0.6**, que son trámites
externos y necesita dos decisiones que no puedo tomar yo.

Como 0.6 depende de gestiones externas y no de código, **la fase 1 ya empezó**: el arnés de validación del
ADR 008, por el lado que no necesita ni cámara ni video — las métricas y el reporte. De la fase 1 queda
abierto lo que necesita clips y una segunda persona (pasos 4 y 5), así que **la fase 2 ya arrancó también**:
el esquema de datos, encima de él la ingesta, encima de los dos un equipo simulado que ya entrega por HTTP
de verdad, el worker que convierte eventos aceptados en casos y cierra los que nadie atendió, y `ops-api`,
que es la cola por la que alguien los mira y que pide credencial. Y desde hoy la consola misma, que era lo
último que le faltaba a la fase 2: cinco rutas en Next.js encima de los endpoints que ya existían. La
autenticación de operadores estaba puesta en la fase 4 y se adelantó, porque la auditoría del caso la
necesitaba antes; las transiciones eran la deuda de la fase 3 y se pagaron el mismo día, porque sin actor no
había cómo escribirlas, y detrás de ellas salieron los agregados, que son el otro punto de esa fase y el que
dice si las anteriores midieron algo.

De la fase 4 quedan las cuatro cosas que no son la cola: el refresco en vivo por SSE, el mapa dentro del
detalle del caso, y las vistas de tendencia por conductor y de salud de la flota.

### Hecho el 31 de diciembre

**Y ahora hay pantalla.** Son 924 pruebas de Python en el repositorio —39 nuevas— más 26 del lado de la
consola, y ninguna migración: lo que había que escribir era la interfaz encima de los endpoints que las dos
sesiones anteriores dejaron listos ([ADR 037](adr/037-la-consola-no-le-habla-a-ops-api-desde-el-navegador.md)).

`console/` es un paquete del workspace de pnpm con cinco rutas: `/entrar`, `/casos` —la cola, con los filtros
en la URL y la paginación por la llave opaca del ADR 032—, `/casos/[caso]` —los hechos, la evidencia entera,
la auditoría y las seis acciones del ADR 035— y `/indicadores`, la tabla de los tres números del ADR 036 por
flota, conductor o equipo.

La decisión de la que cuelga todo lo demás es que **el navegador no conoce a `ops-api`**. El navegador le
habla a la consola y la consola le habla a `ops-api`, así que el token opaco del ADR 034 vive en una cookie
`httpOnly` que ningún script puede leer, y `ops-api` sigue sin necesitar CORS porque nadie de afuera lo llama.
La guarda no es una convención: `cliente.ts` y `sesion.ts` empiezan con `import "server-only"`, y un
componente de cliente que los importe no compila. Es el mismo criterio con el que el permiso vive en la
columna y la transición en una función de Postgres —la regla donde no se puede saltar— aplicado al único lado
donde saltársela es un import distraído.

Lo demás son tres decisiones de pantalla:

1. **Una cola es una URL.** Los filtros son formularios `method="get"`, así que
   `/casos?severidad=critical&vencidos=true` se pega en un chat y le abre a otra persona exactamente lo que
   estabas mirando. Un valor que no esté en el contrato se ignora en vez de reventar: una URL vieja tiene que
   dar una cola, no un error.
2. **El color está reservado.** Una hoja de estilos a mano, sin framework, y lo único con color son las tres
   severidades, `vencido` y `atendido`. En una pantalla que alguien mira ocho horas, cuando todo tiene color
   no señala nada. Y donde `ops-api` contestó `null` la celda dice `—`, que es la regla del ADR 016 llevada a
   la pantalla: una cobertura que todavía no existe no se pinta como 0%.
3. **El tiempo relativo se calcula en el navegador.** «Hace tres minutos» calculado en el servidor es falso a
   los cuatro; el servidor manda ISO y `Momento.tsx` lo repinta cada quince segundos.

**Dos cosas salieron de escribir esto y arreglaron código de ayer.** La primera: la ventana de los indicadores
iba a ser un par de `datetime-local`, y ese input entrega un instante **sin zona horaria**. Comparado contra
el `now` con zona del servidor eso no da una ventana rara: da un 500. Ahora `ops-api` contesta 422
`ventana-invalida` —«tiene que traer la zona horaria»— y la consola manda ISO con `Z` calculado del lado del
servidor, entre presets de 1, 7, 30 y 90 días.

La segunda es la que justifica `platform/tests/test_tipos_de_la_consola.py`, que lee `console/src/ops/tipos.ts`
y compara campo por campo, y nulo por nulo, contra los modelos de Pydantic de `ops-api`. La primera vez que
corrió encontró que la consola había inventado dos severidades —`high` y `medium`, que no existen ni en el
contrato ni en la base— y que por lo tanto la mitad de la cola se habría pintado con una clase de CSS
inexistente. La prueba está en Python a propósito: esa suite se corre siempre, y una guarda que viviera sólo
dentro de `console/` se ejecutaría cuando alguien se acuerde de entrar a esa carpeta.

### Hecho el 27 de diciembre

**Y ya se puede preguntar si esto sirve.** Son 885 pruebas en el repositorio; 22 nuevas, todas de los
indicadores, y ninguna migración: los tres números que el `PLAN.md` pide para cerrar la fase 3 ya estaban en
la base y lo que faltaba era decidir **sobre qué población se dividen**
([ADR 036](adr/036-los-indicadores-se-calculan-sobre-el-turno.md)).

`GET /v1/indicadores` devuelve incidentes por 1.000 km monitoreados, tiempo de respuesta y tasa de
confirmación, cortados por flota, por conductor o por equipo. La decisión que lo ordena todo es que **la
unidad es el turno**: la ventana elige turnos por `started_at` y un turno cuenta entero del lado en que
empezó. El caso que obliga a decidirlo es el turno nocturno —el que arranca a las 23:00 reparte sus eventos
entre dos días y sus viajes también, cada tabla por una columna distinta—, y contar eventos por `occurred_at`
contra kilómetros por viaje parte el numerador sin partir el denominador: la razón de los dos deja de
significar algo. De paso, el camino correcto es el que tiene índice, porque `events` no tiene ninguno por
`occurred_at`.

Las otras tres decisiones son de honestidad y no de cálculo:

1. **`per_1000km` vale `null`, no cero, cuando no hubo kilómetros monitoreados**, y nunca sale sin su
   `coverage` ([ADR 016](adr/016-incidentes-por-mil-kilometros-monitoreados.md)). Un cero se lee como «no
   pasó nada» cuando lo que pasó es que nadie estaba mirando. La regla está en una función y no repetida en
   cada indicador.
2. **El tiempo de respuesta va en percentiles**, `p50_s` y `p90_s`, y sólo sobre los casos que tuvieron
   acuse. Un promedio con un caso de catorce horas adentro dice setenta y seis minutos, que no le pasó a
   nadie. Los que nadie acusó no son un cero rapidísimo: se cuentan aparte, en `unattended`.
3. **La tasa de confirmación se calcula sólo entre veredictos**, `confirmed_true` contra `false_alarm`. Un
   caso vencido o uno donde el conductor no contestó no son opiniones sobre el detector. Los cinco códigos
   que no son veredicto salen contados aparte, porque explican el tamaño de la muestra: una tasa del 100%
   sobre dos casos de cuarenta no es una tasa.

Dos cosas que no estaban a la vista. **`sum()` sobre un `bigint` vuelve de Postgres como `numeric`**, así que
`Decimal * float` es un `TypeError` y el primer indicador habría reventado en producción con la primera
petición; las pruebas lo encontraron porque corren contra Postgres de verdad y no contra un doble. Y **los
kilómetros sólo pueden contar viajes cerrados**: `monitored_distance_km` llega con el `trip_end`, y contar el
viaje en curso como uno de cero kilómetros bajaría la cobertura de toda la flota a mitad de turno, cada vez
que alguien mira la pantalla.

**El caso ya se mueve, y no por un `update`.** Esto fue antes, el mismo día: 38 pruebas nuevas, 32 de ellas
de las seis transiciones.

Éste era el criterio de salida de la fase 3 escrito en el `PLAN.md`: «un caso no se puede cerrar sin motivo,
ni quedar asignado a dos personas». La forma obvia de cumplirlo era una máquina de estados en Python, y al
escribirla quedó claro que no cumple nada: la consola tenía `update` sobre nueve columnas de `cases` e
`insert` sobre `case_activities`, así que cualquier `update cases set state = 'closed'` se saltaba la máquina
entera y nada obligaba a que la fila de auditoría se escribiera. Lo que se hizo en cambio: **las seis
transiciones son seis funciones de la base, y la consola ya no puede escribir el caso, sólo moverlo**
([ADR 035](adr/035-el-caso-cambia-de-estado-por-una-funcion-no-por-un-update.md), que es el ADR 031 llevado
de una función a seis).

Las dos reglas salieron del grafo y no de una validación. **No se puede cerrar sin motivo** porque a `closed`
sólo se llega desde `resolved` y a `resolved` no se llega sin `resolution_code`: no hay un `if` que lo
compruebe. **Ni asignado a dos personas** porque asignar hace `select ... for update` y compara contra el
dueño que vio la pantalla; hay una prueba que abre las dos transacciones a la vez y comprueba que la segunda
se queda esperando, lee lo que escribió la primera y devuelve 409.

Tres cosas que no estaban a la vista:

1. **Revocar un permiso de tabla revoca también los de columna.** La migración le quita a la consola el
   `update` sobre `cases`, y el `downgrade` no puede devolverlo con un `grant update on cases`: eso le daría
   las dieciocho columnas en vez de las nueve que tenía. La migración carga la lista exacta.
2. **La política de permisos necesitaba vocabulario para restar.** Cada migración lleva una copia congelada
   de lo que concedió y una prueba compara la unión contra `db/permisos.py`; unión no es sólo suma, así que
   ahora también lleva copia de lo que revocó, y la prueba las aplica en orden de revisión.
3. **`case_activities` es append-only por trigger**, así que el `downgrade` que estrecha la restricción de
   acciones tiene que apagar el trigger para borrar las filas `released`. Es el único lugar del repositorio
   donde se borra auditoría, y está escrito así en la migración.

Y una que se encontró de paso: los permisos sobre secuencias estaban declarados y nunca probados, y la
declaración estaba mal para la ingesta y para la consola. Ahora hay una prueba que los compara contra
`pg_sequences` fila por fila.

**La consola ya tiene puerta.** Son 823 pruebas en el repositorio; 34 nuevas, 31 de ellas de la identidad del
operador.

El plan decía «autenticación delegada al Postgres administrado», y al ir a hacerlo resultó que no se podía:
el [ADR 004](adr/004-postgres-administrado-como-unica-base.md) eligió Postgres administrado **sin** elegir
proveedor —Neon, Supabase Cloud o RDS—, así que delegarle la identidad es elegir uno, y meterlo en el camino
crítico de cada petición de la consola. Lo que se hizo en cambio cabe en una frase: **el operador es una fila
de la base, y su sesión un token opaco**
([ADR 034](adr/034-el-operador-es-una-fila-y-la-sesion-un-token-opaco.md)).

La pregunta parecía ser «cómo se verifica una contraseña», que es un problema resuelto y aburrido. La que
importaba era otra: **de dónde sale el actor de la auditoría.** `case_activities.actor` era una cadena libre,
y una cadena libre quiere decir que el día que alguien la escriba mal —o que un operador se vaya y su usuario
se reutilice— la auditoría contesta mal con cara de contestar bien. La respuesta fue la clave foránea:
`cases.assigned_to` y `case_activities.actor` apuntan a `operators`, y eso convierte el criterio de salida de
la fase 3 —«un caso no se puede cerrar sin motivo, ni quedar asignado a dos personas»— en una restricción de
Postgres y no en un `if`. Decidida esa, la contraseña vuelve a ser lo que siempre fue: un detalle.

Lo que costó decidir, en orden:

**El bloqueo por fallos, que se hace mal de tres maneras.** Bloquear la dirección no sirve —un atacante cambia
de IP, un operador no cambia de usuario—, así que se bloquea la credencial. Dejar que lo suelte un
administrador convierte un intento de fuerza bruta en un ticket y en un operador sin consola a las tres de la
mañana, así que son quince minutos y se suelta solo. Y seguir contando intentos mientras está puesto deja que
el atacante lo mantenga bloqueado para siempre, así que no se cuentan. El contador se escribe en su propia
transacción, y es el único lugar del servicio que rompe «una transacción por petición»: la de la petición se
deshace con el 401 y se llevaría el conteo con ella. Se encontró porque la prueba decía `assert 0 == 10`.

**El alta no es un endpoint.** `dar_de_alta()` es una función que corre con el rol administrador, y la consola
no tiene `insert` sobre `operators`; hay una prueba que se lo intenta conectada como `swq_console` de verdad y
espera el `permission denied`. Un servicio que puede crear operadores es un servicio que, tomado, puede crearse
uno y volverse legítimo.

**La dependencia va sobre el router y no sobre cada ruta**, y hay una prueba que recorre `app.routes` y falla
si aparece una ruta sin ella. El olvido que importa no es el de hoy: es el de la ruta que alguien agregue en
marzo.

**La migración 0006 toca datos, y el orden importa.** `case_activities` es append-only por trigger, así que un
actor huérfano no se puede arreglar con un `update`: se da de alta como operador **revocado**, que es la única
manera de que la clave foránea cierre sin reescribir auditoría. Los casos asignados a alguien que no existe sí
se desasignan, pero sólo después de escribir una fila `note_added` que deja dicho a quién estaban asignados.
Perder el dato en silencio era lo barato.

Y se quitó la guarda del [ADR 033](adr/033-la-consola-sin-autenticacion-no-arranca-en-produccion.md):
`crear()` ya arranca en producción, porque ya hay puerta. Es la primera decisión de este registro que se
retira por haberse cumplido y no por haber cambiado de opinión.

**Lo que sigue sin haber es autorización.** Quien tiene sesión puede todo lo que puede la consola. No hay
roles porque todavía no hay dos cosas que haya que hacer distinto, y una columna `role` que nadie lee no
autoriza nada. Tampoco hay segundo factor ni recuperación por correo: la clave la entrega quien da de alta, y
si se pierde se rota.

### Hecho el 25 de diciembre

**Ya hay por dónde mirar los casos.** Son 789 pruebas en el repositorio; 38 nuevas, 34 de ellas de la cola.

`ops-api` existe y sirve dos endpoints de lectura: `GET /v1/casos`, que es la pantalla principal de la
consola, y `GET /v1/casos/{caso}`, que trae el caso con la evidencia que lo compone —cada evento con su
payload entero— y su auditoría. El plan describía la cola en seis palabras, «ordenada por severidad y SLA», y
esas seis palabras escondían dos preguntas ([ADR 032](adr/032-la-cola-ordena-por-severidad-y-pagina-por-llave.md)).

La primera es **cuál de los dos manda.** A las 10:04 la cola puede tener un `info` que venció a las 08:00 y un
`critical` que vence a las 10:08, y no hay orden que ponga a los dos primero. La respuesta no sale de la
técnica sino de qué mide cada cosa: el plazo mide una promesa nuestra, y la severidad mide lo que le puede
estar pasando a alguien a 90 km/h. Manda la severidad; el vencimiento desempata dentro de ella, y `overdue`
viaja como bandera y como filtro pero no como criterio de orden. Un detalle que parecía de implementación y no
lo era: `severity` es texto, así que el orden alfabético dice `critical < info < warning`, casi exactamente el
inverso del que importa — el rango lo arma un `case` construido desde `ORDEN_DE_SEVERIDAD`, que por eso se mudó
de `worker/reglas.py` a `db/enums.py` y ahora lo comparten el worker y la cola.

La segunda es **cómo se recorre una lista que se mueve mientras alguien la trabaja.** El `limit/offset` de
siempre supone que no se mueve, y acá se mueve por diseño: mientras el operador lee la página 1, el worker
abre dos críticos, todo baja dos lugares y la página 2 repite dos casos y nunca muestra los dos que quedaron
en los lugares 51 y 52. Peor que la repetición es el salto: un caso que nadie vio porque entró uno más grave.
La paginación va por llave —el valor exacto de `(severidad, vencimiento, id)`, que es exactamente el orden— y
el cursor se compara como una fila. De ahí sale la única sutileza del SQL: el vencimiento se normaliza con
`coalesce(sla_due_at, 'infinity')` porque una fila con un nulo adentro no se compara, devuelve `null`, y la
paginación se detendría en el primer caso sin plazo. Tampoco hay total: un `count(*)` sobre la cola filtrada
es un segundo recorrido completo para un número que envejece antes de llegar a la pantalla, y a quien trabaja
una cola le hace falta qué sigue, no cuántos faltan.

**Y lo que apareció al mirar la pantalla terminada: no pedía contraseña.** La autenticación de usuarios es de
la fase 4, delegada al Postgres administrado, y eso está bien como orden de trabajo. Lo que no está bien es un
servicio completo y sin puerta, porque **un servicio que arranca y funciona es un servicio que alguien
despliega**, y lo que quedaría expuesto es la cola de la flota entera con nombres de conductores, placas y la
evidencia de cada detección. Así que `crear()` se niega a armar la aplicación cuando el entorno es producción
([ADR 033](adr/033-la-consola-sin-autenticacion-no-arranca-en-produccion.md)). No protege contra un atacante
—quien quiera puede poner `SWQ_ENTORNO=desarrollo`— sino contra la omisión, que es la amenaza de verdad: pasa
de «funcionó por accidente» a «alguien le mintió al entorno a propósito». Es la primera decisión de este
registro que se hace cumplir haciendo que el proceso no levante, y se quita en una línea el día que exista
`shared/auth.py`.

**Lo que deliberadamente no está:** las transiciones del caso. Tomar, reconocer y cerrar con motivo escriben
cada una una fila en `case_activities` con un actor, y hoy no hay de dónde sacar el actor. Una auditoría con
actores inventados es peor que no tener auditoría, porque parece que contesta la pregunta. Hay una prueba que
se conecta como `swq_console` de verdad y pide la cola, para que los grants que la consulta necesita estén
ejercitados y no supuestos.

**El worker también cierra lo que nadie atendió.** Son 751 pruebas en el repositorio; 27 nuevas, 21 de ellas
del barrido.

Esto empezó como «escribir los dos manejadores que faltan» y terminó en que no había nada que escribir
([ADR 031](adr/031-el-barrido-del-reloj-no-pasa-por-el-outbox.md)). `case_sla_due` y `device_silent` estaban
en el vocabulario del outbox desde la primera migración y nadie los había escrito nunca, y la razón resultó
ser estructural: **una fila del outbox la escribe alguien en la misma transacción que hizo el efecto**, y a
esos dos los dispara el paso del tiempo. A las 10:05 nadie abre una conexión y sin embargo el caso crítico de
las 10:00 lleva cinco minutos vencido; el hecho no tiene autor. Los dos temas salieron de la restricción, y lo
que hacía falta ahí era un barrido.

El barrido corre en el mismo proceso, con su propio intervalo, y hace lo único que una consulta no puede
hacer: **cambiar de estado exactamente una vez.** Que la cola de la consola muestre lo vencido es un `where`;
que el caso abandonado se cierre como `auto_closed` / `expired`, quede contado como falla operativa y aparezca
fechado en la auditoría, no. El umbral es de doce horas después del plazo y no de una: un caso vencido hace
diez minutos no está abandonado, está tarde, y lo que se cierra es aquello por lo que ya nadie va a llamar
—marcarle a un conductor por un cabeceo de anteayer no es atender nada, y dejarlo en la cola es cómo el
despachador deja de leerla—.

De ahí salió la tercera forma del permiso, que es la parte que no se veía venir. El worker no puede resolver
casos (ADR 024), así que no tiene `update` sobre `state`, `resolved_at` ni `resolution_code`; concederle esas
tres columnas le daría la capacidad de resolver cualquier caso con cualquier código. **Postgres no sabe
restringir valores con un `grant`, pero sí sabe adjuntar el privilegio a una función**, así que el cierre pasa
por `swq_cerrar_caso_por_vencimiento`, una función `security definer` cuyo cuerpo **es** la restricción: cierra
con un solo estado y un solo código, y sólo si nadie tocó el caso. `db/permisos.py` tiene ahora un `FUNCIONES`
junto a las tablas y las columnas, con su prueba de totalidad: `update cases set resolved_at = now()` sigue
respondiendo `permission denied`, y la misma escritura pasa por la función.

**Lo que deliberadamente no hace:** el equipo callado no produce nada. Cerrarle el turno por silencio pelearía
contra el outbox offline del ADR 020 —en la prueba de modo avión, dos horas sin señal se ven exactamente igual
que un equipo muerto—, y estamparle un `ended_at` a un turno vivo dejaría los eventos siguientes colgando de un
turno cerrado. El cierre por silencio es una **conjetura**, y antes de escribirlo hace falta una regla para
cuándo el equipo reaparece. «Qué equipos llevan callados demasiado tiempo» ya se responde con un `where` sobre
`device_health`, que la ingesta mantiene al día desde los latidos; eso le toca a la consola.

### Hecho el 9 de diciembre

**El worker lee el outbox y abre casos.** Ya hay un camino completo: el equipo detecta, la ingesta acepta y
escribe un aviso, y el worker lo recoge y lo convierte en un caso que alguien va a tener que atender. Son
724 pruebas en el repositorio; 36 nuevas del worker y 12 de permisos.

La primera decisión fue no traer Redis ([ADR 029](adr/029-el-worker-lee-el-outbox-de-la-base-no-una-cola-aparte.md)),
contra lo que decía `ARQUITECTURA.md` §4.3. El `outbox` ya **es** una cola transaccional: la fila y el evento
que la causó entran en el mismo `commit`. Una cola aparte no agregaría esa garantía —la reintroduciría un
nivel más arriba, con el mismo hueco entre «el evento está guardado» y «el aviso se encoló», y con dos
fuentes de verdad en vez de una—. `for update skip locked` da la concurrencia sin coordinación, que es lo
único que se iba a buscar afuera.

La segunda fue la regla de agrupación, que `ARQUITECTURA.md` §6 dejaba enunciada a medias
([ADR 030](adr/030-un-caso-por-turno-y-ventana-y-la-cantidad-sube-un-escalon.md)). Un caso por turno y
ventana, y tres detalles que sólo se ven escribiéndolo:

- **La ventana se mide desde el último evento del caso, no desde su apertura.** Una racha continua es un
  episodio, no seis; medir desde `opened_at` lo partiría en pedazos cada diez minutos. Y como eso solo haría
  que un caso viva para siempre mientras el conductor siga cabeceando, hay un `tope`: pasada esa edad, el
  siguiente evento abre uno nuevo.
- **La cantidad sube un escalón, nunca dos.** Tres advertencias en la ventana son peor que una, pero no son
  una detección crítica: si tres `warning` pudieran saltar a crítico igual que un `critical` de verdad, el
  despachador dejaría de creerle a la palabra.
- **El plazo sale de `opened_at` y no de ahora.** Un caso que escala a los ocho minutos nace vencido, porque
  el crítico tenía cinco. Recalcularlo desde ahora reiniciaría el reloj justo cuando la situación empeora,
  que es al revés: eso es información, no un bug.

Tres decisiones de implementación que valen una línea:

- **El manejador corre en un `savepoint` dentro de la transacción de la fila.** Si falla, su trabajo se
  deshace pero el `attempts++` queda: hace falta saber cuántas veces se intentó algo que no sale. Es el mismo
  patrón que la ingesta usa por fila dentro del lote.
- **La pasada lleva un cursor `id > :desde`.** Sin él, la fila que falla es la que se vuelve a reclamar en el
  ciclo siguiente, y el lazo gira sobre ella mientras las de atrás esperan. El cursor sólo vive dentro de la
  pasada: la próxima arranca de cero y la reintenta.
- **Un tema sin manejador es un fallo, no un éxito.** `device_silent` y `case_sla_due` todavía no tienen
  quién los atienda. Publicarlos sería decir que se procesaron; quedan pendientes, con su `attempts`
  subiendo, y por lo tanto a la vista. *(El 25 de diciembre esos dos temas salieron del vocabulario: ver
  arriba y el ADR 031. La regla sigue en pie para cualquier tema nuevo.)*

El worker también resuelve `shifts.driver_ref` → `driver_id`, el cabo que la ingesta dejó suelto, y tiene su
propio rol `swq_worker`: puede abrir y agravar casos, pero no cerrarlos ni asignarlos, y no ve la telemetría.
Doce pruebas se conectan con ese rol y hacen lo que no debería poder hacer, porque un grant que nadie
ejercita es una suposición. Una de ellas existe por un detalle que no se ve leyendo la política:
`case_activities.id` es un `bigserial`, así que anotar la auditoría necesita `usage` sobre su secuencia
además de `insert` sobre la tabla.

### Hecho el 9 de diciembre (el cliente HTTP)

**El equipo simulado ya entrega por HTTP.** `simulator/swq_simulator/entrega.py` es el `Transporte` de
verdad: pide su token de una hora, manda el lote a `POST /v1/eventos` y traduce el recibo. Son 672 pruebas
en el repositorio; 19 nuevas del cliente y 2 de extremo a extremo.

Lo que obligó a cambiar el protocolo del lado del equipo fue el ADR 028. El `Transporte` devolvía los ids
aceptados, y con eso **el equipo no puede distinguir «todavía no entró» de «no va a entrar nunca»**: un
evento rechazado de forma definitiva volvía a la cola para siempre, ocupando el lugar de los que sí iban a
entrar, que es justo la pérdida de datos que el ADR 028 existe para evitar. Así que ahora devuelve un
`Recibo` y el lazo tiene **tres finales**: lo confirmado se borra, lo que el servidor **no menciona** vuelve
a la cola, y lo rechazado se borra contándolo aparte de los descartes por cola llena —sumarlos escondería
cuál de los dos está pasando—. El cuarto final es el `403`: el equipo revocado deja de hablar y no vuelve.

Dos decisiones de implementación que valen una línea:

- **`urllib` y no `httpx`.** `swq-simulator` sigue sin dependencias de ejecución, porque lo que corre acá es
  lo que un Android con poco disco puede correr. El efecto secundario conviene: la prueba de extremo a
  extremo necesita un socket de verdad, así que prueba la serialización, las cabeceras y los códigos como
  van a viajar, en vez de un atajo en memoria.
- **El `413` se reencola, no se descarta.** Un lote más largo que el tope del servidor no va a entrar nunca
  con ese tamaño, así que descartarlo parece pragmático — y sería perder datos por una discrepancia de
  configuración entre el firmware y el servidor, que es la pérdida que nadie nota hasta que hace falta el
  video. Se reintenta con espera y el hueco en `seq` hace visible el problema: alguien tiene que bajar
  `tamano_lote`, y no es el equipo.

**Y la prueba de modo avión**, que es la que ninguna de las otras podía hacer: dos horas de turno con la
señal caída, con la cola más chica que lo que el turno produce, y después el drenaje. Corre el simulador
contra la ingesta real por un socket —`Equipo → urllib → uvicorn → FastAPI → SQLAlchemy → Postgres`, sin un
doble en el medio— y verifica en la base lo que el ADR 020 promete: que **ninguna detección se perdió**, que
lo que se perdió fueron latidos, que el hueco en `seq` está explicado por un `device_fault` con
`fault=storage_full`, y que la ingesta anunció cada evento una sola vez. Vive en `platform/tests/` porque
necesita Postgres, e importa `swq_simulator`; el simulador no importa `swq_platform` ni sabe que existe
(ADR 021). CI ya la corre: el trabajo de Python corre `uv run pytest` en la raíz.

**La ingesta recibe.** `platform/swq_platform/ingest_api/` tiene los dos endpoints que un aparato en una
cabina ajena puede tocar —`POST /v1/token` y `POST /v1/eventos`— montados sobre el andamiaje común de
`shared/`. Son 32 pruebas nuevas en `platform/tests/test_ingesta.py`, contra Postgres de verdad y por HTTP
de verdad.

Primero el andamiaje, que es lo que `ingest-api` y `ops-api` tienen que hacer igual: la fábrica de la
aplicación, la configuración perezosa, el identificador de petición, el registro en JSON, la forma de un
error, el tope del cuerpo y una transacción por petición. No sabe qué es un evento ni qué es un caso, y esa
ignorancia es lo que permite que los dos servicios lo compartan. De ahí salieron dos ADR, y los dos
documentan una trampa que **no produce ningún error**: el 025, que un `async def` con una consulta
bloqueante adentro funciona en pruebas y detiene el proceso entero bajo carga sin que ninguna consulta se
vea lenta; y el 026, que un mensaje de error en texto libre convierte cada corrección de redacción en un
cambio de comportamiento del firmware instalado, porque del otro lado hay un Android que decide comparando
cadenas.

Después la ingesta, y las dos decisiones que la definen:

- **El token es opaco y se verifica contra la base, no un JWT** (ADR 027). Lo que se compra con la consulta
  por petición es que revocar un equipo robado valga desde la petición siguiente, en vez de desde que venza
  su token — y cerrar esa ventana con un JWT exige la misma consulta que el JWT existía para evitar. La
  credencial de larga vida va con `scrypt` y los parámetros guardados dentro del hash; el token va con
  `sha256`, porque son 32 bytes aleatorios y no hay diccionario que probar contra ellos. El rechazo viene en
  tres formas porque el equipo hace tres cosas distintas: `credencial-invalida` y `token-vencido` mandan a
  pedir un token nuevo, y `equipo-revocado` manda a **dejar de hablar**. Un equipo que no existe recibe
  exactamente la misma respuesta que uno con el secreto malo, y se verifica siempre contra un hash de
  relleno antes de mirar el resultado: distinguirlos diría qué equipos existen.
- **El lote se acepta por evento, y un rechazo definitivo se dice explícito** (ADR 028). Esto salió de un
  borde del ADR 020 que no se ve hasta escribir el endpoint: su regla —lo que no se confirma vuelve a la
  cola— supone que todo lo no confirmado algún día entra, y un evento que un bug de firmware dejó inválido
  no entra nunca. Sin un rechazo explícito, un campo mal llena el outbox del aparato y empieza a descartar
  eventos buenos, así que un bug de un campo se convierte en pérdida de datos. Y un duplicado va en
  `accepted`, no en `rejected`: si no, el único lote que importa —el que se reintenta después de un corte—
  sería el que falla.

Tres cosas que costaron encontrar y quedan escritas donde se van a volver a necesitar:

- **Declarar el cuerpo como `bytes` en la firma no alcanza.** Con `Content-Type: application/json` FastAPI
  parsea primero y valida después, así que lo que llega a la firma es una lista y la validación contra
  `bytes` falla con un 422 antes de entrar al endpoint. El texto original de cada evento hace falta
  —`unknown_events.raw_json` guarda lo que llegó byte por byte— así que el cuerpo se lee de la petición con
  una dependencia `async`, y la mezcla es correcta: leer el cuerpo es E/S no bloqueante y va en el bucle de
  eventos, las consultas son bloqueantes y van en el pool de hilos (ADR 025).
- **`on conflict (event_id)` no atrapa una violación de `(device_id, seq)` con un `event_id` distinto.** Esa
  no es el conflicto declarado y aborta la sentencia entera, así que el lote completo va en un `savepoint`
  y, si cae, se rehace fila por fila con el suyo: sólo cae la mala. Firmware que reusó una secuencia no
  arrastra al lote.
- **`events.shift_id` es una llave foránea y el `shift_start` no siempre viene en el mismo lote.** Cuando
  falta, se crea un turno mínimo, y queda sin `driver_ref` a propósito: la ingesta no tiene `update` sobre
  esa columna (ADR 024), el dato está en el payload del evento que sí se guardó, y reconciliarlo es trabajo
  del worker, que es quien puede escribir ahí.

Y una prueba que vale la pena nombrar porque cubre el único hueco que las otras 31 dejaban: todas corren
como superusuario, así que no dicen nada sobre lo que de verdad separa a este servicio de los demás —sus
permisos en Postgres. `test_los_permisos_de_la_ingesta_alcanzan_para_el_camino_completo` levanta la
aplicación con el rol `swq_ingesta` y le manda un lote que toca ocho tablas. Basta que a una le falte un
`insert` o una columna en el `update` para que el lote entero se caiga en producción y en ninguna prueba.

### Hecho el 5 y el 8 de diciembre

- **El protocolo de grabación propia** (`docs/GRABACION.md`): qué cumple cada uno de los seis clips, el
  comando de `ffmpeg` que da frame rate constante, el guion y dónde van los archivos. De paso, una
  corrección en el contrato: la escala KSS tiene **nueve** puntos, no diez, y el enum de los tres lenguajes
  se arregló con ella.
- **La hoja de campo, y cómo imprimirla** (`docs/GRABACION_PASO_A_PASO.md` y `scripts/hacer_pdf.py`). La
  planilla de KSS del ADR 022 se llena en el carro, cada diez minutos, mientras se graba: en el celular no
  se llena, así que se imprime. El script es stdlib pura y escribe el PDF sin dependencias.

**El video no entra al repositorio.** Es la cara de quien graba, que es dato biométrico bajo la Ley 1581:
se queda en el disco de quien grabó, no se le hace `git add` y no se sube a ningún servicio. En `.gitignore`
desde el principio, y conviene que siga siendo una decisión consciente y no un olvido.

### Hecho el 4 de diciembre

**El esquema de datos, primer paso de la fase 2.** Catorce tablas en `platform/swq_platform/db/`, dos
migraciones de Alembic y 54 pruebas contra un Postgres de verdad. Son 593 pruebas en el repositorio.

Lo que se decidió, que es la parte que importa:

- **Tres cosas con tres ciclos de vida.** El evento es inmutable y se guarda para siempre; el caso es lo
  que alguien atiende y cambia de estado; la telemetría es cruda, voluminosa y de retención corta. El
  sistema anterior tenía las tres aplastadas en una tabla de posiciones y un log de estados, y por eso no
  se podía ni auditar un evento ni borrar telemetría vieja sin tocar lo demás.
- **El sobre en columnas, el payload en `jsonb`, y lo que la consola filtra en columnas generadas**
  (ADR 023). Los diecisiete tipos del contrato comparten el sobre y no comparten nada más. Las cinco cifras
  por las que la consola filtra —`duration_ms`, `confidence`, `speed_kmh`, `odometer_km`, `perclos`— son
  columnas generadas y persistidas que leen el payload: son indexables y **no se pueden escribir**, así que
  no pueden desviarse de la evidencia. Esa desviación es exactamente la falla del sistema anterior, donde
  la mitad del dato vivía en un campo de texto y la otra mitad en columnas que la ingesta llenaba a mano.
- **`events` no está particionada**, aunque sea la tabla que más va a crecer. Postgres no permite una llave
  única que no incluya la columna de partición, y había que elegir entre particionar por fecha y que
  `event_id` sea único. La idempotencia no es negociable: sin ella, un reintento del equipo tras una pérdida
  de red es un evento de fatiga contado dos veces. `telemetry_samples` sí está particionada por rango,
  porque ahí no hay nada que deduplicar.
- **La procedencia la impone la base, no el código** (ADR 024). El ADR 012 decía que ningún número del
  simulador cuenta como resultado y que la procedencia es obligatoria; hasta ayer eso era una columna y la
  disciplina de quien escribe el código. Ahora son dos roles de Postgres con permisos por columna:
  `swq_console` **no tiene `insert` en `events`** —ni una fila—, `swq_ingest` no tiene ningún permiso sobre
  `cases`, la ingesta puede cerrar un turno pero no reasignarlo, y la consola puede asignar un conductor
  pero no mover `opened_at`. Encima, dos triggers de append-only sobre `events` y `case_activities` que
  rechazan todo `update` y todo `delete`, redundantes con los permisos a propósito: un permiso protege de
  lo que hace el servicio, no de lo que hace alguien con una sesión de superusuario.
- **Dos pruebas de totalidad, que son el mecanismo y no un adorno.** Una compara los tipos de evento de la
  base contra `PAYLOADS` del contrato; la otra recorre cada combinación de rol, tabla y acción y falla si
  **sobra** un permiso. La primera obliga a escribir una migración cuando el contrato gane un tipo; la
  segunda atrapa el `grant` de más que alguien agregue sobre una tabla nueva, sin que nadie tenga que
  acordarse de actualizar la prueba.

Y lo que las pruebas del esquema **no** hacen: saltarse. Si el entorno no trae un DSN,
`platform/tests/conftest.py` levanta un clúster propio con `initdb` —no hace falta Docker— y si tampoco
puede, falla. Un `skip` en un log verde no se distingue de un `pass`, y nada de lo que se está probando
—columnas generadas, particiones, triggers, permisos por columna— existe en un sustituto como SQLite: una
prueba contra SQLite diría que todo está bien sobre un esquema que no es el que se despliega. CI ahora
levanta un servicio de `postgres:18`, y `platform/tests/test_entorno.py` verifica que el DSN del servicio
llegó al entorno, porque si no llegara las pruebas estarían corriendo contra el clúster de repuesto sin
que nadie lo notara.

Dos cosas quedan anotadas donde van a confundir a alguien:

- **`ARQUITECTURA.md` §6 tiene la lista de `kind` vieja** — es anterior al ADR 013 y todavía nombra
  `microsleep`, `yawn`, `head_nod` y `phone_use`. El esquema sigue al contrato, no a §6.
- **`telemetry_samples` se crea particionada y vacía.** El contrato v1 no tiene ningún productor de
  muestras de telemetría; el denominador de kilómetros sale de `odometer_sample`. La tabla existe porque
  la retención y las particiones son decisiones de esquema y es más barato tomarlas ahora que con datos
  adentro.

### Hecho el 3 de diciembre

- `docs/DATASETS.md`: inventario de datasets con licencias **verificadas en la fuente**, los borradores
  de solicitud a NTHU-DDD y DMD, y una sección nueva sobre licencias de pesos preentrenados.
- Búsqueda de datasets de uso libre para entrenar. Resultado: **no existe ninguno limpio**. Ver abajo.
- **Taxonomía v1 decidida:** 17 tipos en 6 familias, con señales, eventos y casos separados como tres
  contratos. Queda escrita en `PLAN.md` §2, subfase 0.3.
- La definición del MVP pasó a **incidentes por 1.000 km monitoreados**, con su cobertura.
- **El contrato de eventos v1, escrito y verificado en los tres lenguajes.** 17 payloads en Pydantic, el
  sobre con sus cuatro validadores, el JSON Schema versionado, los tipos de TypeScript y Kotlin generados
  desde él, y un corpus de 43 archivos escritos a mano que leen las pruebas de los tres lenguajes.
  Python 163 pruebas, TypeScript 46, Kotlin 6. CI tiene ahora un trabajo por lenguaje y un paso que
  regenera los artefactos y falla si algo quedó desfasado.
- Toolchain de TypeScript (pnpm 12 + biome 2) y un módulo Gradle de JVM puro con kotlinx.serialization.
- **Los ADR, subfase 0.4: dieciséis archivos en `docs/adr/`.** Los doce del plan, que eran decisiones ya
  tomadas y vivían sólo en `ARQUITECTURA.md` y en este archivo, más cuatro que salieron al construir el
  contrato: la taxonomía de 17 tipos, `shift_id` en vez de `driver_id`, la licencia verificada en los pesos
  y la métrica por kilómetro monitoreado. Cada uno trae las opciones descartadas y, en la última sección, el
  costo que ya aceptamos — que es la parte que sirve dentro de seis meses.
- `tests/test_adr.py`: la regla "toda decisión no obvia agrega un ADR" no quedó declarada en un README. La
  prueba comprueba numeración sin huecos, las cuatro secciones, el índice completo y que no haya una
  referencia a un ADR que no existe.
- **Hardware investigado y elegido sobre papel, subfase 0.5** → `docs/HARDWARE.md`, con la elección en el
  ADR 017. Requisitos con número, tres candidatos con precio y fuente, costo por equipo y lo que falta
  verificar. Dos hallazgos cambiaron la decisión; están abajo.
- **Las tres verificaciones de 0.6 que no necesitaban a nadie más.** Dos cambiaron algo: MediaPipe queda
  fuera del producto y los landmarks pasan a ser trabajo nuestro (ADR 018), y el QCS6490 es `v68`, así que
  el ADR 017 deja de estar condicionado. Abajo el detalle.
- **El primer pedazo de la fase 1: el arnés de medición** (`detector/swq_detector/harness/`, seis módulos,
  141 pruebas). Son funciones puras sobre una anotación de referencia y un
  stream de eventos del contrato: no abren video, no cargan pesos, corren en 0,04 s en CI. Tres reglas del
  proyecto quedaron escritas como tipos y no como advertencias en un README: una `Tasa` no se puede
  construir sin su tiempo monitoreado (ADR 016), una corrida no se puede evaluar sin declarar su
  `Procedencia` y el Markdown de un simulador abre diciendo que no es un resultado (ADR 012), y la regla de
  emparejamiento —uno a uno, con los duplicados en su propia columna— es el ADR 019 nuevo.
- **La vuelta sobre los puntos flojos de ese arnés**, que dejó cuatro cosas que no estaban:
  `acuerdo.py` mide el desacuerdo entre dos etiquetados del mismo clip y de ahí sale el p95 que va a fijar
  la tolerancia del ADR 019 (se niega a sugerirla con menos de cinco pares); `archivos.py` define la corrida
  en disco —manifiesto, anotación y `eventos.ndjson`, leído con el `parse` del contrato, el mismo de la
  ingesta— y `python -m swq_detector.harness` la mide sin escribir Python; hay una corrida sintética fijada
  en el repositorio con su reporte guardado al lado, para que ninguna cifra se mueva sin salir en un diff; y
  la cobertura pasó a ser dos, estricta y laxa, porque la cámara tapada y el clip nocturno salían con el
  mismo número (addendum del ADR 016). Lo que **no** se pudo cerrar es la tolerancia misma: necesita clips
  doblemente etiquetados, así que por ahora el reporte avisa que el valor que usó está sin medir.
- **El simulador hostil** (`simulator/swq_simulator/`, seis módulos, 95 pruebas). Es el equipo falso que
  produce el mismo contrato que producirá el equipo real, con las fallas que ya se sabe que van a pasar:
  reloj de pared que miente y deriva mientras el monótono no retrocede, outbox que se llena y descarta por
  clase, red que pierde el lote, que lo entrega y pierde la respuesta, que acepta medio lote y que lo
  entrega desordenado, y tipos de evento que el servidor todavía no conoce. La decisión difícil no era el
  código sino la política: **qué se pierde cuando lo que sobra son eventos**, que es el ADR 020 nuevo — se
  descarta de lo reconstruible a lo irrenunciable, lo más viejo primero dentro de la clase, nunca en
  silencio, y nunca las transiciones de monitoreo (sostienen la cobertura del ADR 016) ni el turno
  (sostiene la atribución del ADR 014). La prueba de punta a punta es un turno de dos horas sin señal: se
  pierden latidos, no se pierde ni una detección, y cuando vuelve la red el servidor recibe el
  `device_fault` que explica el hueco de `seq`.
- **El lazo cerrado: el equipo falso tocándole un clip anotado al arnés** (`harness/libreto.py`, 34
  pruebas, 479 en todo el repositorio). Hasta acá las métricas se probaban contra eventos armados a mano
  en una fábrica del banco, que es justo lo que no se puede embarcar: sin outbox, sin secuencia y sin
  entrega. Ahora el camino es completo —`anotación → equipo → outbox → entrega → servidor → corrida →
  reporte`— y lo que se mide es lo que **llegó al servidor**, no lo que el equipo quiso mandar. La pieza
  que esto resuelve es que **el arnés no podía verificarse a sí mismo**: una `Fidelidad` declara por
  construcción qué va a pasar (este episodio no se detecta, este otro llega 400 ms tarde, acá la cámara
  está tapada un minuto), todo por índice y por milisegundo y nunca por probabilidad, y entonces el
  reporte tiene una respuesta conocida de antemano. Una cifra que no coincide con el libreto es un bug
  del arnés, no una opinión. La corrida fija `detector/tests/corridas/simulada-01/` es el ejemplo: 8
  episodios, 7 detectados, 1 duplicado, 2 falsas alarmas, 90% de cobertura, 400 ms de latencia, con el
  Markdown completo guardado al lado. Lo que quedó decidido es la dirección de la dependencia: el banco
  importa al equipo simulado y nunca al revés (ADR 021 nuevo), porque al revés sería un equipo que conoce
  la métrica con la que lo miden. Y el ADR 020 se encontró con el 019 en una prueba: un outbox chico sin
  red descarta latidos, eso deja un hueco en `seq`, y el arnés **se niega a medir** ese stream en vez de
  contar como si no hubiera pasado nada.

### Tres cosas que estaban mal, arregladas

Antes de avanzar a lo siguiente, lo que quedaba torcido del paso 2:

| Qué estaba mal | Cómo quedó |
|---|---|
| CI podía estar rojo en `main` y nadie se enteraba | `main` está protegida: los cuatro trabajos de CI son **checks requeridos**, con historial lineal, sin force push y sin excepción para el administrador. Un push directo a `main` ahora se rechaza; todo entra por pull request |
| La tolerancia del ADR 019 seguía elegida a ojo, y no se sabía si eso importaba | `harness/sensibilidad.py` mide la otra pregunta, la que sí se puede medir hoy |
| El lockfile recordaba un paquete que no existe, y el fallo salió lejos de su causa | Una guarda en `tests/test_estructura.py` lo atrapa antes, en el trabajo de Python |

**La tolerancia.** Cuál es la correcta sigue sin saberse: ese número sale de la dispersión entre dos
etiquetadores y hasta que haya clips doblemente etiquetados no existe. Pero *cuánto decide esa constante*
sí se puede medir hoy, y es una pregunta distinta: el barrido vuelve a emparejar el mismo stream a varias
tolerancias y reporta cuánto salta la tasa de detección entre dos vecinas. Sobre la corrida fija
`simulada-01` el barrido es plano —los episodios duran más que los 400 ms de latencia del libreto, así
que el evento cae adentro con tolerancia o sin ella—, y eso es un resultado: el 87,5% que publica ese
reporte es del libreto y no de la constante. Con episodios de un segundo y 2 s de latencia la misma
corrida salta de 0% a 100% entre ±500 y ±1000 ms, y ahí el barrido lo dice en letras. La deuda del ADR 019
sigue abierta, pero pasó de declarada a medida. `python -m swq_detector.harness sensibilidad <corrida>`.

**El lockfile.** `console/` iba a ser miembro del workspace de pnpm y no llegó a serlo; el lockfile se
quedó con el importer. `pnpm install --frozen-lockfile` se niega, el fallo aparece en el trabajo de
TypeScript —lejos de donde se originó— y hace falta `--lockfile-only --force` para podarlo, porque un
`--lockfile-only` a secas da el lockfile por actualizado. `device/` y `console/` se quedan como están: sus
README dicen "vacío hasta la fase 4/5" y eso es una señal puesta a propósito, no una carpeta olvidada. Lo
que faltaba no era borrarlas, era la guarda. Son 498 pruebas ahora.

### El criterio de etiquetado, y por qué cambió de forma

`docs/ETIQUETADO.md`. Lo que parecía un documento de instrucciones —cómo marcar un video— resultó ser una
decisión de diseño, y de las grandes: **la anotación es el techo de todo lo que podamos afirmar.** Si la
referencia es floja, una tasa de detección del 95% dice que el detector se parece a quien etiquetó.

El problema concreto es que de los cuatro tipos de episodio de referencia, **tres no son cosas que alguien
vea**. Nadie ve un PERCLOS: es una proporción sobre una ventana, y un etiquetador que escribe «0,31» está
estimando. Nadie ve un nivel de somnolencia: la escala KSS es una autoevaluación, la responde quien tiene
sueño, no quien lo mira. Y un microsueño tampoco se ve, se deriva de un cierre y un umbral — el ADR 013 ya
lo había sacado de la taxonomía por esto mismo. Marcar los cuatro de la misma manera hubiera puesto la
intuición del etiquetador debajo de todas las cifras, y además hubiera hecho ininterpretable el acuerdo
entre dos personas: no se sabría si discrepan en lo que vieron o en lo que concluyeron.

Entonces el ADR 022: **el etiquetador marca tramos de lo que vio y nada más** —cierres de párpado con el
criterio P80, mirada fuera de la vía, tramos de conducción, y los tramos donde afirma haber marcado *todos*
los cierres— y lo demás se deriva por regla. Un episodio de cierre prolongado es un cierre más largo que el
umbral declarado en la hoja; las ventanas de PERCLOS salen de los mismos cierres y **sólo** dentro de los
tramos exhaustivos, porque un 0,0 donde nadie miró y un 0,0 con los ojos abiertos se ven iguales en una
tabla. La somnolencia no se deriva de nada: entra con una fuente externa declarada o no entra, y el
convertidor se niega.

Dos consecuencias que no se ven venir. Una: **la hoja de marcas es lo que se versiona**, y `anotacion.json`
se regenera de ella — misma forma que la corrida fija del ADR 021, para que el umbral con el que se derivó
quede escrito al lado de las marcas en vez de ser una constante que alguien eligió una vez. Dos: la
somnolencia de referencia no va a existir en las grabaciones propias salvo que se capture el KSS **durante**
la grabación, lo que convierte una decisión de etiquetado en un requisito del protocolo de grabación — la
planilla se llena en el carro, no después.

El vistazo al espejo es el caso que mejor muestra el criterio. Se marca, aunque dure medio segundo y no
vaya a ser ningún episodio: el umbral de la hoja decide cuáles son episodios. Si el etiquetador filtrara a
ojo, la regla de producto se colaría adentro de la referencia y después no habría cómo medir si la regla
era buena.

`harness/etiquetado.py` y 34 pruebas. `python -m swq_detector.harness etiquetar <hoja> <anotacion.json>`.
Lo que falta es lo que no depende de mí: los clips y el segundo etiquetador.

### Los dos hallazgos del hardware

**La cámara no puede ir por USB.** La idea obvia —una tableta Android robusta con una cámara IR USB— está
descartada por documentación, no por preferencia: AOSP describe el camino UVC para *"lightweight use cases
such as video chatting and photo kiosks"*, dice que no sirve para *"high-resolution and high-speed
streaming"*, y su configuración de ejemplo topa 1280×720 a **15 fps**. A 15 fps un parpadeo de 150 ms son
dos cuadros y la velocidad de apertura no se puede medir. Además depende de que el fabricante haya
compilado el kernel y registrado el proveedor de cámara externa, así que no es algo que podamos agregar a un
equipo ajeno. **El equipo se especifica con la cámara en el bus MIPI.**

**Rockchip no está en la lista de NPU de LiteRT.** La página oficial lista Qualcomm, MediaTek, Google Tensor
(beta), Intel y Samsung. En un RK3588 la NPU se usa con RKNN, que es otra cadena de herramientas y otro
formato. Como el runtime es lo único que no se puede cambiar después sin repetir la fase 2, eso decidió el
SoC: Qualcomm. De paso, dos correcciones verificadas en la fuente: NNAPI está deprecado **desde Android 15**
y Google **no publica fecha de remoción** —el "2027" que estaba en `ARQUITECTURA.md` venía de fuentes
secundarias—, y el delegado clásico de GPU no está marcado como deprecado.

Y la disyuntiva que el plan planteaba, 940 nm contra 850 nm, resultó falsa: Guardian, de Seeing Machines,
usa LEDs centrados en **las dos**. De su documento público de gafas salió además un criterio de aceptación
que podemos adoptar tal cual y medir con un instrumento de mano: transmitancia IR mayor al 50% y
reflectancia menor al 20% a 940 nm. Las gafas polarizadas no estorban; las que fallan son las **gafas de
seguridad industrial** con lente humo y antiempañante, que es justo lo que usa una flota. Eso habilita una
prueba barata antes de comprar nada: medir las gafas que de verdad usan los conductores.

### El reparto de validación entre los tres lenguajes

Esto salió al escribir las pruebas y conviene tenerlo a la vista, porque "validamos contra el esquema"
suena a que valida todo:

| Capa | De las 21 reglas, atrapa | Qué se le escapa |
|---|---|---|
| Pydantic, en el servidor | 21 | Nada. Es la puerta |
| JSON Schema, y por lo tanto `ajv` en la consola | 11 | Todo lo que compara dos campos entre sí |
| kotlinx.serialization, en el equipo | 3 | Rangos, patrones, listas vacías, formatos de fecha |

JSON Schema no puede expresar "`perclos` tiene que superar a `threshold`": no hay forma de comparar dos
campos. Y kotlinx comprueba forma, no restricciones. Los números están fijos en pruebas, así que moverlos
tiene que ser una decisión.

La consecuencia para la fase 5: **el equipo no puede detectar que armó un evento inválido.** Lo encola y
lo manda, y el rechazo llega del servidor cuando el hecho ya pasó. Así que un 422 no puede contar como
entregado — si la cola borra el evento al recibir un 4xx, la evidencia se pierde en el único lugar donde
todavía existía.

### Una trampa de macOS que costó un rato

Los cuatro paquetes del workspace dejaron de importar sin un solo mensaje de error. Causa: algo en la
máquina le pone la bandera `UF_HIDDEN` a los archivos de `.venv/lib/python3.13/site-packages`, y
**Python 3.13 se salta en silencio los `.pth` marcados como ocultos** (`site.addpackage` retorna sin
avisar). No es uv: una instalación recién hecha sale limpia y queda oculta minutos después.

Arreglado de raíz haciendo que `pytest` importe los paquetes por ruta (`pythonpath` en `pyproject.toml`)
en vez de depender de la instalación editable. `chflags nohidden .venv/lib/python3.13/site-packages/*.pth`
desbloquea `uv run` cuando vuelva a pasar.

### El hallazgo de licencias, que cambió el plan de ML

Se buscaron datasets de somnolencia de uso libre en Hugging Face, Kaggle, Roboflow, Zenodo, IEEE
DataPort y GitHub. **Ninguna fuente pública está limpia para entrenar los pesos de un producto
comercial.** Todo cae en dos cubetas:

| Cubeta | Ejemplos | Problema |
|---|---|---|
| Procedencia clara, licencia restrictiva | DROZY, CEW, RT-BENE, UL-DD | Dicen explícitamente que no |
| Etiqueta permisiva, procedencia turbia | Roboflow Universe, espejos de Kaggle | Un CC BY 4.0 de quien no es dueño de las imágenes no otorga nada |

La segunda es la peligrosa porque *parece* resuelta. En Roboflow el CC BY 4.0 es **el valor por defecto
cuando quien sube no especifica licencia**, su plan público limita el uso a "internal, non-commercial
use", y Roboflow no representa nada sobre la procedencia.

**Lo que cambia:** el problema no son los datos, son los pesos. La etapa que necesita millones de
imágenes —cara y landmarks— no la entrenamos nosotros, viene de un modelo preentrenado. Ahí hay que
verificar la licencia **de los pesos**, no del repositorio: InsightFace tiene código MIT que dice
"no limitation for both academic and commercial usage" y pesos "for non-commercial research purposes
only", en el mismo repositorio. YuNet (OpenCV Zoo) sí es MIT en código y pesos.

Esto valida el diseño de tres etapas por una razón no prevista: **confina el problema de licencias a la
etapa 1**, donde un modelo permisivo lo resuelve. La etapa 2 necesita miles de recortes, no millones, y
esos los grabamos nosotros — como ya exigía la restricción técnica de usar la cámara IR definitiva.

### Lo que dieron las verificaciones de 0.6

Las tres que no necesitaban a nadie más. Dos cambiaron algo.

**1. MediaPipe queda fuera del producto, y los landmarks se vuelven trabajo nuestro.** La página oficial de
Google del Face Landmarker **no declara licencia** del `face_landmarker.task`. La única declaración que
existe la hace un espejo de la comunidad en Hugging Face, que dice `apache-2.0` y lo atribuye a los PDF de
Google — pero un tercero no otorga licencia sobre un archivo ajeno. Decisión en el ADR 018: admisible como
herramienta de medición en banco, no embarcable. El costo es real y conviene no disimularlo: la etapa 1
queda reducida a **detectar la cara** con YuNet, y los puntos del ojo pasan a la etapa 2, con nuestro
propio dato. La fase 2 se alarga.

**2. YuNet pasa la prueba, con un riesgo residual anotado.** El `LICENSE` que vive en el **mismo directorio
que el `.onnx`** es MIT (Shiqi Yu, 2020) — que es exactamente la verificación que exige el ADR 015, y no la
del README. El README fija el origen con *commit*, y el repositorio de entrenamiento aguas arriba es BSD-3.
Lo que apareció de nuevo: el dato con el que se entrenó, **WIDER Face, es CC BY-NC-ND**. Un autor otorgando
MIT sobre pesos entrenados con dato no comercial. No lo resolvemos —es materia legal abierta y depende de
jurisdicción—, lo dejamos escrito: nos apoyamos en la concesión explícita del autor, y si un contrato de
cliente pide garantía de propiedad intelectual sobre el modelo, esto es lo primero que va a un abogado. Y no
es evitable cambiando de modelo: casi todo detector de caras abierto se entrenó sobre WIDER Face.

**3. El QCS6490 es Hexagon `v68`, y `v68` está en la lista de LiteRT.** El ADR 017 deja de estar
condicionado. El número sale del mapeo de SoC a arquitectura HTP de ExecuTorch (`QCM6490 → HtpArch.V68`,
2 MB de VTCM), y el repositorio de AI Hub de Qualcomm lista el QCS 6490 entre sus plataformas IoT y LiteRT
entre sus runtimes. Falta cerrarlo con una tabla de Qualcomm: `docs.qualcomm.com` y el portal de AI Hub se
renderizan por JavaScript y no se pudieron leer desde acá. Dos fuentes independientes dan el mismo número,
así que no bloquea; se pide confirmación por escrito en la cotización del ODM.

### Hecho el 24 de noviembre

- Re-evaluación completa de la arquitectura por capas → `docs/ARQUITECTURA.md`.
- Plan de construcción por fases hasta el MVP → `docs/PLAN.md`.
- Repositorio inicializado y conectado a `thomaszambrano/SWQ` (privado).
- `.gitignore` con exclusión de secretos, datasets y modelos.
- Se incorporó `docs/PLAN_ML_DETECCION.md`, que detalla la parte de ML del detector.
- Subfases 0.1 y 0.2 ejecutadas: estructura del monorepo, workspace de uv, ruff, mypy estricto,
  pytest, pre-commit y CI en GitHub Actions.

### Corrección de 0.2: la guarda de secretos estaba declarada, no probada

0.2 se había marcado como hecha sin cumplir su criterio de salida. Tres huecos reales:

| Hueco | Por qué importaba |
|---|---|
| pre-commit sólo tenía `detect-private-key` | Busca bloques PEM. Un PAT de GitHub le pasa por el lado, y un PAT es lo que ya se filtró una vez en este proyecto |
| CI sólo corría en los push a `main` | Una rama de trabajo no se revisaba hasta abrir el pull request, que es cuando ya hay historial que reescribir |
| No había prueba de que un PAT fuera rechazado | El criterio de salida de 0.2 dice literalmente que si no se prueba que la guarda funciona, no existe |

Cómo quedó: gitleaks es el primer hook de pre-commit y corre en los dos jobs de CI, con una sola
versión que una prueba verifica contra el workflow. CI corre en los push de todas las ramas.
`scripts/verificar_gitleaks.py` arma un PAT de grano fino **sintético en tiempo de ejecución** y
comprueba detección, especificidad de la regla y control negativo.

Lo que se verificó de verdad, no por declaración:

- Un commit real en un clon desechable, con un error de lint y un PAT sintético: hook de secretos y
  ruff en `Failed`, `git commit` con código 1, **ningún commit creado**.
- La prueba sabe ponerse roja: apuntada a un escáner falso que nunca encuentra nada, falla.
- En CI: `10 passed`, sin ningún skip. La prueba **falla en vez de saltarse** cuando la variable `CI`
  está puesta, porque un skip y un pase se ven casi iguales en un log verde.

La lección, que aplica al resto del plan: una guarda configurada y una guarda probada no son lo mismo,
y el único criterio de salida que vale es el que falla cuando debe fallar.

### Matiz entre `PLAN.md` y `PLAN_ML_DETECCION.md`

Los dos dicen cosas distintas sobre grabar sin la cámara IR definitiva, y los dos tienen razón en su ámbito:

- **Para construir el arnés y la línea base**, sirve cualquier video: webcam, celular, carro particular.
  El arnés es infraestructura de software y no depende de la cámara.
- **Para entrenar y validar las cabezas IR**, no sirve: el dato de entrenamiento tiene que venir de la misma
  cámara que verá en producción. Ese es el conjunto de oro de verdad y exige el hardware definitivo.

O sea: se empieza hoy sin hardware, pero ningún número medido con webcam se puede presentar como resultado
en IR, y el conjunto de oro se regraba cuando llegue el equipo.

### Decisiones tomadas

Esta tabla queda como resumen. **El lugar donde viven las decisiones ahora es [`docs/adr/`](adr/)**, con las
opciones descartadas y la consecuencia de cada una; este archivo se reescribe cada sesión y un ADR no se
vuelve a tocar.

| Decisión | Motivo corto |
|---|---|
| Backend en FastAPI, no en TypeScript | El detector es Python de todas formas; escribir el contrato dos veces es donde se cuelan los bugs |
| Next.js solo para la consola | Es frontend, no backend |
| Postgres administrado como única base | El caso es una máquina de estados: necesita transacciones y restricciones |
| Telemetría a 1 Hz solo alrededor de los eventos | 1,4 millones de filas al día en vez de 7,2 |
| El arnés de validación se construye antes que el detector | El proyecto anterior nunca se midió contra nada |
| El MVP se construye sin hardware, con un simulador de equipo | No hay cámara IR ni cabina todavía, y esperar no aporta |
| Los tipos de Kotlin se generan y **se compilan ya**, en un módulo JVM puro | Sin un Gradle que los compile, "el contrato es igual en tres lenguajes" sería una intención, no un hecho verificado. Sin SDK de Android: la app después sólo lo consume |
| El conductor **se identifica en el equipo al iniciar turno** | Atribución auditable sin reconocimiento facial, que metería el MVP de lleno en dato biométrico sensible. Corrección manual desde la consola cuando alguien olvide marcar turno |
| Métrica principal: incidentes por **1.000 km monitoreados**, nunca sin su cobertura | Normalizar sobre el kilometraje total premiaría al vehículo con la cámara tapada |
| Los datasets públicos sirven para **medir**, no para entrenar lo que se vende | Verificado leyendo las licencias: ninguna fuente pública está limpia para entrenar un producto comercial. Ver `DATASETS.md` §3 |
| La licencia de un peso preentrenado se verifica **en los pesos**, no en el repositorio | InsightFace: código MIT sin limitación comercial declarada, pesos restringidos a investigación no comercial, en el mismo repo. Es el patrón por defecto, no la excepción |
| **Taxonomía v1: 17 tipos en 6 familias**, con señales, eventos y casos como tres contratos separados | Mezclarlos duplica la máquina de estados del caso en dos lugares. Y el equipo no puede emitir `device_offline`: si está desconectado, no manda nada |
| Sin tipo `microsleep`; la observabilidad es **una sola transición**; bostezo y cabeceo son señales | Una cámara observa cierre de párpado, no un microsueño. Tres eventos para el mismo instante inflan el conteo sin agregar información |
| Generador de tipos **propio**, en Python, en vez de `json-schema-to-typescript` más algo para Kotlin | El esquema es nuestro y es regular, y lo que hace falta en Kotlin es una forma concreta (`sealed interface` con `@JsonClassDiscriminator`) que los generadores genéricos no producen bien. Dos cadenas de herramientas externas para lograr algo peor no se paga. La defensa contra un generador propio con bugs es que lo generado tiene que compilar y pasar el corpus |
| El corpus de oro se escribe **a mano**, nunca generado desde los modelos | Generado sólo probaría el generador. A mano, los archivos **son** la especificación, y un cambio que rompa el contrato tiene que romper un archivo |
| Las reglas que cruzan campos viven **sólo en el servidor** | JSON Schema no puede comparar dos campos, así que de las 21 reglas la consola ve 11 y el equipo 3. El servidor es la puerta; el equipo y la consola sólo tienen que coincidir en la estructura |
| El sobre lleva `shift_id`, **no `driver_id`** | El equipo no debería afirmar identidad en cada evento. Un turno mal marcado se corrige con un `UPDATE` en vez de reescribir el histórico, y el dato personal queda en una tabla en vez de en millones de filas |

### Siguiente tarea

Terminar la fase 0, que quedó desglosada en subfases en `PLAN.md` §2:

| Subfase | Estado |
|---|---|
| 0.1 Repositorio y estructura | **Hecho** |
| 0.2 Herramientas y CI | **Hecho y verificado** (el toolchain de TypeScript se pospuso a 0.3) |
| 0.3 **Contrato de eventos v1** | **Hecho y verificado.** Los tres lenguajes compilan contra el mismo contrato y leen el mismo corpus |
| 0.4 Los ADR de las decisiones ya tomadas | **Hecho.** Treinta y siete ya, y una prueba que sostiene la regla |
| 0.5 Hardware investigado, sin comprar | **Hecho.** `HARDWARE.md` y el ADR 017 |
| 0.6 Gestiones externas (datasets, flota) | **Mi parte, hecha.** Las tres verificaciones están cerradas; lo que queda necesita decisiones tuyas |

Lo inmediato: **0.6**, que no es código y por eso se olvida hasta que bloquea. Las tres verificaciones que
podía hacer yo están hechas (abajo, "Lo que dieron las verificaciones de 0.6"). Lo que queda de 0.6 no lo
puedo hacer yo: decidir con qué afiliación se piden NTHU-DDD y DMD, enviar esas dos solicitudes, pedir una
cotización de datasets DMS —preguntando por escrito si los equipos dejan instalar software propio y si
entregan la señal cruda— y conseguir una flota o un vehículo con conductor. Están en la lista de bloqueos de
abajo.

Mientras eso avanza, la **fase 1 — el arnés de validación** (ADR 008) ya arrancó por donde no depende de
nadie. En orden, y con lo hecho marcado:

| Paso de la fase 1 | Estado |
|---|---|
| 1. Métricas y reporte, sobre secuencias sintéticas | **Hecho.** `detector/swq_detector/harness/`, 141 pruebas, sin video |
| 1b. Acuerdo entre etiquetadores, formato en disco y CLI | **Hecho.** `acuerdo.py`, `archivos.py`, `python -m swq_detector.harness` |
| 2. El arnés completo: entra video con metadatos, salen eventos y reporte | **Hecho en lo que no necesita video.** `harness/libreto.py` cierra el lazo con el equipo simulado y la corrida fija `simulada-01` tiene su respuesta conocida (ADR 021). Falta la punta izquierda: el detector del paso 4, y el conjunto fijo de clips |
| 3. El simulador hostil (ADR 012) | **Hecho.** `simulator/swq_simulator/`, 95 pruebas: reloj desviado, outbox con la política del ADR 020, red que pierde, corta, acepta a medias y desordena |
| 4. Línea base geométrica sobre clips de webcam | Necesita tu decisión sobre el conjunto fijo de clips de CI |
| 5. Criterio de etiquetado y doble etiquetado | **El criterio, hecho.** `docs/ETIQUETADO.md` y el ADR 022; `harness/etiquetado.py` convierte la hoja de marcas en la anotación. **El doble etiquetado, no**: necesita clips y una segunda persona |

Lo que ya se puede decir del arnés: mide falsas alarmas por hora **sobre conducción anotada y sobre tiempo
monitoreado** (son dos números distintos y el reporte muestra los dos), latencia con signo, PERCLOS contra
referencia sólo si las rejillas de ventanas coinciden, cobertura por estado de monitoreo —estricta y laxa,
que es la diferencia entre un clip difícil y una cámara tapada— y pérdidas de rostro. Lee una corrida de
disco, la mide desde la línea de comandos, y compara dos etiquetados del mismo clip para decir cuánto se
contradicen. Y ya hay quien le dé streams: el simulador produce eventos del contrato con red mala y reloj
desviado, que es lo que va a probar la ingesta de la fase 2 antes de que exista un equipo. Y ya se le dan:
el libreto le toca un clip anotado al equipo falso y mide lo que llega, con el resultado sabido de antemano.
Lo que todavía **no** mide: nada real, porque no hay un solo clip anotado en el repositorio — y ningún número
que salga del simulador cuenta como resultado de detección, que es para lo que el arnés exige declarar la
`Procedencia`.

Y como los dos pasos que quedan de la fase 1 dependen de clips y de una segunda persona, **la fase 2 ya
arrancó** por donde no depende de nadie:

| Paso de la fase 2 | Estado |
|---|---|
| Esquema de datos con migraciones | **Hecho.** Diecinueve tablas, siete migraciones, 66 pruebas contra Postgres; ADR 023 y 024 |
| API de ingesta sobre el andamiaje de `shared/` | **Hecho.** `shared/` con la fábrica, el identificador de petición, el registro, la forma del error y el tope del cuerpo; ADR 025 y 026 |
| Identidad del equipo: credencial propia y token corto | **Hecho.** `scrypt` sobre el secreto, token opaco de una hora verificado contra la base, y revocación que vale desde la petición siguiente (ADR 027) |
| Ingesta idempotente con detección de huecos de `seq` | **Hecho.** Idempotente por `event_id`, el lote se acepta por evento (ADR 028), los huecos van al outbox por rangos y los tipos desconocidos se guardan textuales |
| Cliente de envío del simulador, y la prueba de modo avión en CI | **Hecho.** `entrega.py` con `urllib`, cero dependencias de ejecución; y `platform/tests/test_modo_avion.py`, dos horas de turno sin señal contra la ingesta real por un socket |
| Worker: de evento aceptado a caso | **Hecho.** Lee el outbox con `skip locked`, una fila por transacción (ADR 029); agrupa por turno y ventana con la cantidad subiendo un escalón (ADR 030); rol `swq_worker` propio |
| Worker: el barrido del reloj | **Hecho.** Cierra como `auto_closed` / `expired` los casos vencidos que nadie atendió en doce horas, por fuera del outbox y con el permiso sobre una función y no sobre las columnas (ADR 031) |
| API de la consola: la cola de casos | **Hecho.** `GET /v1/casos` y `GET /v1/casos/{caso}`, ordenadas por severidad y después por plazo, paginadas por llave y no por desplazamiento (ADR 032) |
| API de la consola: la puerta | **Hecho.** El operador es una fila, la sesión un token opaco de doce horas, diez fallos bloquean la credencial quince minutos, y `cases.assigned_to` y `case_activities.actor` son claves foráneas a `operators` (ADR 034). Sin autorización todavía |
| API de la consola: las transiciones del caso | **Hecho.** Seis funciones `security definer` —asignar, soltar, acusar, resolver, cerrar, anotar— y la consola sin `update` sobre `cases`; un caso no se cierra sin motivo ni queda asignado a dos personas (ADR 035) |
| Agregados: por 1.000 km monitoreados, respuesta y confirmación | **Hecho.** `GET /v1/indicadores`, una sola consulta sobre el turno como unidad, sin migración y con los `null` como parte del contrato (ADR 036) |
| La consola | **Hecha la primera vuelta.** Next.js, cinco rutas: la puerta, la cola con filtros en la URL, el detalle con la evidencia y las seis acciones, y los indicadores. El navegador no conoce a `ops-api` y el token vive en una cookie `httpOnly` (ADR 037). Falta el refresco en vivo, el mapa y las dos vistas de tendencia |

### Cómo se trabaja en este repositorio

```
uvx pre-commit install        # una vez: engancha el hook de git
uvx pre-commit install-hooks  # una vez: compila gitleaks (necesita Go)
uv sync --all-packages        # entorno de Python
uv run pytest                 # pruebas
uv run ruff check . && uv run mypy
pnpm install                  # workspace de TypeScript: contracts/ts y console
pnpm --filter @swq/console test && pnpm --filter @swq/console typecheck
```

La consola necesita a `ops-api` en `http://127.0.0.1:8001` —`SWQ_OPS_API` lo cambia—, y ese puerto no es el
de por omisión a propósito: la ingesta ya ocupa el 8000, así que levantar los dos servicios sin decir nada
deja al segundo sin arrancar.

Sin `install-hooks`, la prueba de la guarda de secretos se salta en local, avisando. En CI no se salta
nunca: ahí falla.

Las pruebas del esquema necesitan Postgres y no necesitan que lo tengas corriendo: si el entorno no trae
`SWQ_DATABASE_SUPERUSER_URL`, levantan un clúster propio con `initdb` y lo apagan al terminar. Hace falta
Postgres instalado, no en el PATH: `initdb` y `pg_ctl` no quedan en el PATH en ninguna instalación habitual,
así que `platform/swq_platform/postgres.py` los busca en las cuatro rutas de siempre (el instalador de macOS,
los dos homebrew y Debian). Si no hay ni DSN ni binarios, esas pruebas **fallan**, no se saltan.

Python se fija en 3.13 con `.python-version`, y uv lo descarga solo. mypy corre en **estricto** desde el
primer día: activarlo después nunca pasa, porque cuando ya hay código el costo de ponerlo en verde hace que
se posponga para siempre.

`uv sync` **a secas rompe el entorno**: la raíz es `package = false` con `dependencies = []`, así que
sincroniza sólo el grupo `dev` y desinstala pydantic y los cuatro paquetes del workspace. Siempre
`--all-packages`, que es lo que corre CI.

**En macOS, `uv run python -m swq_contracts.schema` falla con `ModuleNotFoundError`, y no es culpa del
proyecto.** `uv run` le pone la bandera `hidden` de macOS a los `.pth` de `site-packages`, y Python 3.13.12
dejó de procesar los `.pth` marcados como ocultos (`Skipping hidden .pth file`, visible con `python -v`).
Resultado: los cuatro paquetes del workspace, que están instalados en modo editable, desaparecen del
`sys.path`. `chflags nohidden` lo arregla hasta el siguiente `uv run`, que lo vuelve a marcar. La salida es
pasar la ruta a mano:

```bash
PYTHONPATH=contracts:detector:platform:simulator uv run python -m swq_contracts.schema
```

`pytest`, `ruff` y `mypy` no se enteran: `pyproject.toml` les declara `pythonpath`. Y CI tampoco, porque
`UF_HIDDEN` no existe en Linux — así que esto rompe sólo en la máquina de quien desarrolla, que es la peor
forma de romperse. Versiones donde se vio: uv 0.11.3 y CPython 3.13.12.

`main` está protegida y **no acepta push directo**: los cuatro trabajos de CI son checks requeridos, el
historial tiene que ser lineal y la regla vale también para el administrador. Todo entra por pull request,
incluso un cambio de una línea. Es la única forma de que "CI en verde" signifique algo en la rama que todo
el mundo lee.

### Las ramas del repositorio

`main` es la línea de integración: **todo** está ahí, siempre en verde, y es la rama por defecto.
Encima de esa misma historia lineal hay siete ramas que marcan las entregas que alguien iría a
buscar sueltas. No son ramas de trabajo paralelo ni se reescribió nada: son marcas.

| Rama | Cierra en | Qué entregó |
|---|---|---|
| `fase-0/plan-y-arquitectura` | `542af20` | Arquitectura, plan y desglose de la fase 0 en subfases |
| `fase-0/datasets-y-taxonomia` | `1801e6b` | Datasets con sus licencias verificadas y la taxonomía v1 |
| `fase-0/contrato-v1` | `4df0d75` | 0.3: el contrato de eventos v1 compilando en los tres lenguajes |
| `fase-0/decisiones-adr` | `3fd5e03` | 0.4: dieciséis ADR y la prueba que sostiene la regla |
| `fase-1/arnes-de-metricas` | `a70a43d` | Paso 1: las métricas y el reporte, sin un solo video |
| `fase-1/simulador-hostil` | `e0c9c2d` | Paso 3: el equipo falso con reloj que miente, outbox acotado y red mala |
| `fase-1/corridas-simuladas` | `148cabe` | Paso 2: el lazo cerrado — el equipo falso le toca un clip anotado al arnés |

`fase-0/decisiones-adr` marca el corte con el que cerró 0.4, no el registro de decisiones: ahí hay
dieciséis ADR, y los cuatro que vinieron después —017 a 020, más el refinamiento del 020 que salió
de escribir el simulador— están en `main`. **Para leer las decisiones, `docs/adr/` en `main`; para
ver con qué se cerró la subfase, la rama.** Una rama no es el lugar donde vive un ADR, porque un
ADR se revisa y la rama se queda quieta.

Las subfases que no tienen rama son 0.1, 0.2, 0.5 y 0.6: los cimientos y la CI **son** el
repositorio entero, y el hardware y las gestiones externas viven en `docs/` y se leen desde `main`
sin más. Marcarlas habría sido ruido con forma de orden.

De aquí en adelante, un paso que deja una pieza propia se trabaja en su `fase-N/<paso>` y se fusiona
a `main` al cumplir su criterio de salida; la rama se queda como marca del cierre. Lo demás va
directo a `main`.

### Bloqueos y gestiones externas en curso

- [ ] **Decidir con qué afiliación se piden NTHU-DDD y DMD.** Los borradores están listos en
      `DATASETS.md` §7 y §8; no puedo enviar correo, firmar una licencia ni declarar una afiliación.
- [x] ~~Verificar la licencia de los pesos de MediaPipe y la procedencia de YuNet.~~ **Hecho el 3 de
      diciembre**, y cambió el plan de ML: ADR 018 y `DATASETS.md` §4.
- [x] ~~Verificar la versión de arquitectura Hexagon del QCS6490.~~ **Hecho el 3 de diciembre: es `v68`**, y
      está en la lista de LiteRT. El ADR 017 deja de estar condicionado. Queda pedirle al ODM que lo
      confirme por escrito, porque el número viene de una cadena de herramientas de terceros.
- [ ] Preguntar por escrito, en las solicitudes de cotización de equipos DMS comerciales, si permiten
      instalar una aplicación propia y si entregan la señal cruda. Ningún fabricante lo publica.
- [ ] Medir con un instrumento de mano la transmitancia y la reflectancia a 940 nm de las gafas que de
      verdad usan los conductores de la flota que se consiga. Criterio: >50% y <20% (ver `HARDWARE.md` §5).
- [ ] Pedir cotización a un vendedor comercial de datasets DMS, para tener el precio de la vía limpia.
- [ ] Conseguir una flota o un vehículo con conductor para grabar (se necesita en la fase 6).
- [ ] **Grabar los seis clips de webcam.** El protocolo está escrito desde el 5 de diciembre en
      `docs/GRABACION.md` —qué cumple cada clip, el comando de `ffmpeg` que da frame rate constante, el
      guion de los seis y dónde van los archivos— y el paso a paso para hacerlo sin leer nada más está en
      `docs/GRABACION_PASO_A_PASO.md`, que `python scripts/hacer_pdf.py` convierte en el PDF de la hoja de
      campo para llevar impresa. Son unos veinte minutos de grabación y desbloquean el
      paso 4 de la fase 1. Sirven para la geometría y para CI, **no** para afirmar una tasa de somnolencia.
- [ ] **Decidir quién es el segundo etiquetador.** El criterio ya está escrito (`docs/ETIQUETADO.md`) y la
      cuenta del acuerdo lleva semanas hecha; lo que falta es una segunda persona que marque los mismos
      clips sin hablar con la primera. Es lo único que puede sacar la tolerancia del ADR 019 de estar
      elegida a ojo. Ojo con una trampa: **quien actuó los cierres no puede ser uno de los dos
      etiquetadores de su propio clip**, porque sabe dónde están. Para esa medición conviene más bajar
      UTA-RLDD, que es somnolencia real y de descarga directa, y cuya condición de «cuando haya arnés que
      lo consuma» ya se cumplió.
- [ ] **Capturar el KSS durante las grabaciones propias.** Consecuencia del ADR 022: sin una planilla de
      autoevaluación llenada cada diez minutos *durante* la grabación, esos clips no van a tener somnolencia
      de referencia. La planilla y la escala de nueve puntos están en `GRABACION.md` §5.
- [ ] Revocar el token de GitHub que quedó en texto plano en el chat del 24 de noviembre.
