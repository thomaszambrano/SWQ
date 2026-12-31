# platform

**Qué vive aquí:** los servicios de servidor. `db/` es el esquema de datos y sus migraciones, `shared/` es
el andamiaje común, `ingest_api/` recibe de los equipos, `ops_api/` sirve a la consola, `worker/` agrupa
eventos en casos.

**Qué no:** lógica de detección. El servidor nunca decide si alguien está dormido: eso ya viene decidido.

## El esquema de datos

Catorce tablas, y tres cosas con tres ciclos de vida distintos que el sistema anterior tenía aplastadas en
una tabla de posiciones y un log de estados:

- **el evento** es inmutable y se guarda para siempre; llega con su llave de idempotencia puesta por el equipo
  y nunca se actualiza,
- **el caso** es lo que alguien atiende y cierra, y por lo tanto cambia de estado,
- **la telemetría** es cruda, voluminosa y de retención corta, y por eso está particionada por rango.

El idioma del esquema es inglés y el de los identificadores de Python es español (`ARQUITECTURA.md` §4.2):
las tablas y columnas viajan a la consola y al contrato, y el código de alrededor lo lee gente que trabaja
en español.

| Archivo | Qué decide |
|---|---|
| `db/base.py` | La convención de nombres, para que los nombres de las restricciones vengan del esquema y no de Postgres |
| `db/modelos.py` | Las diecinueve tablas. Es la declaración; quien pone la base así es una migración |
| `db/enums.py` | El vocabulario del servidor —estado del caso, código de resolución, acción, tema del outbox—, separado del contrato porque no viaja en ningún evento; y el orden de las severidades, que el contrato declara sin ordenar |
| `db/permisos.py` | Qué puede hacer cada servicio. La política, no su aplicación (ADR 024) |
| `db/comparacion.py` | Cómo se compara el esquema declarado contra el de una base, en un solo lugar |
| `db/dsn.py` | De dónde sale la cadena de conexión. Dos variables, porque son dos privilegios |
| `db/migrar.py` | Correr las migraciones desde Python y no sólo desde la línea de comandos |
| `db/migraciones/versions/` | `0001` el esquema, las particiones, los triggers y la siembra; `0002` los roles y los permisos; `0003` las credenciales y los tokens de los equipos; `0004` el rol del worker; `0005` el cierre por vencimiento; `0006` la identidad del operador; `0007` las transiciones del caso |
| `postgres.py` | Un Postgres efímero levantado con `initdb`, para pruebas y desarrollo sin Docker |

Las dos decisiones de forma están en el [ADR 023](../docs/adr/023-el-sobre-en-columnas-el-payload-en-jsonb.md)
—sobre en columnas, payload en `jsonb`, columnas generadas para lo que la consola filtra— y en el
[ADR 024](../docs/adr/024-la-base-impone-la-procedencia-no-el-codigo.md) —la consola no puede insertar un
evento, y eso lo impone Postgres y no el código—.

## El andamiaje común

`shared/` es lo que `ingest_api` y `ops_api` tienen que hacer igual y que, si cada uno lo hiciera por su
cuenta, terminaría distinto. No sabe qué es un evento ni qué es un caso, y esa ignorancia es lo que permite
que los dos servicios lo compartan sin que uno arrastre al otro.

| Archivo | Qué decide |
|---|---|
| `shared/app.py` | La fábrica. Arma la aplicación con las guardas en el orden correcto y los dos endpoints de salud |
| `shared/configuracion.py` | De dónde sale la configuración, y que se lea al **crear** la aplicación y no al importar el módulo |
| `shared/peticion.py` | El identificador de petición: lo acuña el servidor, nunca el cliente, y viaja en un `ContextVar` |
| `shared/registro.py` | El registro en JSON, con el identificador inyectado y sin payloads ni credenciales adentro |
| `shared/errores.py` | La forma de un error: `problem+json` con un URN estable (ADR 026) |
| `shared/middleware.py` | El tope del cuerpo —que cuenta los bytes, no sólo cree el `content-length`— y una línea de acceso por petición |
| `shared/basedatos.py` | El motor, el pool y una transacción por petición |
| `shared/secretos.py` | La criptografía y nada más: scrypt con sus parámetros dentro del hash, el hash de relleno contra el oráculo de tiempos y la huella SHA-256 |

Tres decisiones de forma, que es donde se mete el error caro:

1. **El identificador de petición es la guarda más externa, y la red de errores va por dentro de ella.** El
   manejador de `Exception` que uno registra en FastAPI no corre en la ruta: corre en `ServerErrorMiddleware`,
   que está por fuera de todo middleware, y ahí el `ContextVar` ya se restableció. El 500 salía sin
   `request_id` —justo el error que más falta hace poder rastrear— y por eso hay un `LimiteDeError` propio.
2. **`/salud` no toca la base y `/listo` sí.** No son el mismo endpoint con dos nombres: el primero es el que
   mira el orquestador para reiniciar el proceso, y si dependiera de la base, una caída de Postgres de treinta
   segundos reiniciaría todas las réplicas a la vez. El segundo es el que mira el balanceador para mandar
   tráfico, y ahí «todavía no puedo trabajar» sí es la respuesta correcta.
3. **Los endpoints se escriben con `def`, no con `async def`** ([ADR 025](../docs/adr/025-los-endpoints-son-sincronos-y-corren-en-el-pool-de-hilos.md)).
   SQLAlchemy acá es síncrono, y un `async def` con una consulta adentro detiene el bucle de eventos del
   proceso entero sin que ninguna consulta se vea lenta.

## La ingesta

```bash
uv run uvicorn --factory swq_platform.ingest_api:crear
```

Con `--factory`, porque la aplicación se arma llamando a una función y no existe al importar el módulo:
importar no puede exigir que `SWQ_DATABASE_URL` ya esté puesta.

Es el servicio con el límite de confianza más tenso del proyecto —del otro lado hay aparatos en cabinas
ajenas, y cualquiera puede estar en manos de quien no debería—, y de ahí salen sus tres reglas: escribe y casi
no lee (sus permisos no incluyen `cases` ni para seleccionar, ADR 024), la identidad sale de la credencial y
nunca del cuerpo (ADR 005), y un tipo desconocido se guarda crudo mientras un tipo conocido con datos
inválidos se rechaza.

Son dos endpoints, en el orden en que un equipo los usa:

| Endpoint | Qué hace |
| --- | --- |
| `POST /v1/token` | Cambia el secreto de larga vida del equipo por un token opaco de una hora. Es el único sin autenticar. |
| `POST /v1/eventos` | Recibe un lote de eventos del contrato v1, con el token en `Authorization: Bearer`. |

### La identidad

El secreto se aprovisiona una vez, con un operador al lado del equipo, y de ahí en adelante en el servidor
sólo queda su hash de `scrypt`. El token que lo reemplaza es opaco y se verifica contra la base en cada
petición (ADR 027): revocar un equipo robado surte efecto en la petición siguiente, y no cuando venza su
token. En `device_tokens` se guarda el `sha256` del token y no el token, porque un volcado de esa tabla no
debe alcanzar para hablar como un equipo.

El rechazo viene en tres formas, y las tres son distintas porque el equipo hace tres cosas distintas:

| Respuesta | `type` | Qué hace el equipo |
| --- | --- | --- |
| `401` | `sin-credencial`, `credencial-invalida` | Pide un token nuevo. |
| `401` | `token-vencido` | Pide un token nuevo, sabiendo que su credencial sirve. |
| `403` | `equipo-revocado` | **Deja de hablar.** Reintentar es un equipo robado insistiendo. |

`enrolar()` no es un endpoint y no va a serlo: la ingesta —que es el servicio expuesto— no tiene permiso
para escribir en `device_credentials`, sólo para leerla.

### El lote

La respuesta es `200` con un recibo que clasifica **cada evento**, no el lote entero (ADR 028):

```json
{"accepted": ["01a2…"], "rejected": [{"indice": 3, "type": "urn:swq:error:evento-invalido", "…": "…"}],
 "stored": 1, "unknown": 0}
```

- `accepted` — se guardó, o ya estaba. El equipo lo borra de su outbox. **Un duplicado va acá**: si no, el
  único lote que importa —el que se reintenta después de un corte— sería el que falla.
- `rejected` — está mal de una manera que reintentar no arregla, con su razón. El equipo también lo borra.
- Lo que no aparece en ninguna de las dos no se procesó, y el equipo lo reencola (ADR 020).

Cuatro cosas que el endpoint hace y que no se ven en la firma:

1. **El `device_id` sale del token.** El del sobre se compara, y si no coincide el evento se rechaza como
   `equipo-suplantado` en vez de corregirse: un evento atribuido a quien no lo mandó es peor que uno que no
   entró.
2. **Abre el turno y el viaje que los eventos referencian.** `events.shift_id` es una llave foránea y el
   `shift_start` no siempre viene en el mismo lote, así que cuando falta se crea un turno mínimo. Queda sin
   `driver_ref`: de quién es el turno lo decide la consola, y la ingesta no tiene `update` sobre esa columna
   (ADR 024). El dato está en el payload del evento, y reconciliarlo es trabajo del worker.
3. **Reporta los huecos de `seq` al outbox.** Un hueco es la única evidencia de pérdida que tiene el sistema,
   y nadie más lo va a notar. Va por rangos y no por número suelto, y no se repite si ya hay un aviso sin
   publicar para el mismo rango.
4. **Lee el cuerpo crudo.** El texto original de cada evento se conserva byte por byte, porque
   `unknown_events.raw_json` tiene que guardar lo que llegó: una vuelta por `dict` y de vuelta a JSON ya
   reordena claves y normaliza números.

## La consola

```bash
uv run uvicorn --factory swq_platform.ops_api:crear --port 8001
```

El puerto va escrito: por omisión uvicorn toma el 8000 y la ingesta ya lo pide, de modo que levantar los dos
servicios sin decir nada deja al segundo sin arrancar. `console/` busca este servicio en
`http://127.0.0.1:8001` salvo que `SWQ_OPS_API` diga otra cosa.

Es el reverso exacto de la ingesta. Del otro lado no hay aparatos ajenos sino operadores de una central, y
eso invierte las reglas: lee casi todo, no puede escribir evidencia —la consola no tiene `insert` sobre
`events`, ni una fila ([ADR 012](../docs/adr/012-el-mvp-se-construye-con-simulador.md), hecho
permiso de Postgres en el [ADR 024](../docs/adr/024-la-base-impone-la-procedencia-no-el-codigo.md)); un evento es
lo que dijo un equipo, y si la consola pudiera escribirlo dejaría de ser prueba de que algo pasó—, y no ve los
secretos de la flota, porque `device_credentials` no aparece en sus permisos ni con `select`.

| Endpoint | Qué hace |
| --- | --- |
| `GET /v1/casos` | La cola, por severidad y plazo. Filtra por `estado`, `severidad`, `vencidos` y `equipo`; se pagina con `desde` y `limite`. |
| `GET /v1/casos/{caso}` | El caso con su evidencia —los eventos que lo componen, con el payload entero— y su auditoría. |
| `POST /v1/casos/{caso}/asignacion` | Tomar el caso, o asignárselo a alguien. `if_assigned_to` dice a quién creía la pantalla que lo tenía. |
| `DELETE /v1/casos/{caso}/asignacion` | Devolverlo a la cola. Lo puede hacer cualquiera y queda su nombre. |
| `POST /v1/casos/{caso}/acuse` | «Lo estoy atendiendo yo»: para el reloj del tiempo de respuesta, y exige ser el dueño. |
| `POST /v1/casos/{caso}/resolucion` | Resolver con `resolution_code` y, si hace falta, `cause`. |
| `POST /v1/casos/{caso}/cierre` | Cerrar uno resuelto. No recibe motivo: ya está puesto desde que se resolvió. |
| `POST /v1/casos/{caso}/notas` | Anotar el caso sin moverlo, incluso uno ya cerrado. |
| `GET /v1/indicadores` | Incidentes por 1.000 km monitoreados, tiempo de respuesta y tasa de confirmación. Corta con `desde`, `hasta`, `agrupar` (`flota`, `conductor`, `equipo`), `equipo` y `conductor`. |

Tres decisiones de la cola, y están en el
[ADR 032](../docs/adr/032-la-cola-ordena-por-severidad-y-pagina-por-llave.md):

1. **La severidad manda sobre el plazo.** Lo intuitivo es ordenar por `sla_due_at`, y eso pone un `info`
   vencido hace dos horas arriba de un `critical` que vence en cuatro minutos. El plazo mide una promesa
   nuestra; la severidad mide lo que le puede pasar a alguien a 90 km/h. `overdue` viaja como bandera y como
   filtro, no como criterio de orden.
2. **Se pagina por llave y no por desplazamiento.** Un `offset` sobre una cola que alguien está trabajando se
   corre: entre la página 1 y la 2 el worker abrió dos críticos, todo bajó dos lugares, y la página 2 repite
   lo que ya se vio y se salta lo que no. La llave es `(severidad, vencimiento, id)`, que es exactamente el
   orden, y un cursor que no se entiende se rechaza con 400 en vez de volver al principio.
3. **No hay total.** Un `count(*)` sobre la cola filtrada es un segundo recorrido completo de la consulta
   cada vez, y devuelve un número que envejece antes de llegar a la pantalla; a quien trabaja una cola le
   hace falta qué sigue, no cuántos faltan.

Sin `estado`, la cola es `resolved_at is null`, que es literalmente el predicado del índice parcial
`ix_cases_abiertos`: la consulta que la consola repite cada pocos segundos se resuelve contra un índice del
tamaño de la cola abierta y no del histórico entero.

**Y tiene puerta.** El operador es una fila de `operators`, su clave vive aparte en `operator_credentials`
como un hash de scrypt, y la sesión es un token opaco de 32 bytes del que la base guarda sólo el SHA-256
([ADR 034](../docs/adr/034-el-operador-es-una-fila-y-la-sesion-un-token-opaco.md), que levanta la guarda del
[ADR 033](../docs/adr/033-la-consola-sin-autenticacion-no-arranca-en-produccion.md) y deja la consola
arrancando en producción). `POST /v1/sesion` es el único endpoint sin autenticar, y la dependencia está puesta
sobre el router y no sobre cada ruta: hay una prueba que recorre `app.routes` y falla si aparece una ruta
nueva sin ella, porque el olvido que importa no es el de hoy sino el de la ruta que alguien agregue en marzo.

Tres decisiones de la puerta, y la tercera es la que decide:

1. **Diez fallos bloquean la credencial quince minutos, y el bloqueo se suelta solo.** Se cuenta la credencial
   y no la dirección —un atacante cambia de IP, un operador no cambia de usuario—, el reloj no se estira
   mientras está puesto —si no, el atacante lo deja bloqueado para siempre—, y el contador se escribe en su
   propia transacción, que es el único lugar del servicio que rompe «una transacción por petición»: la de la
   petición muere con el 401 y se llevaría el conteo con ella.
2. **El alta no es un endpoint.** `dar_de_alta()` es una función que corre con el rol administrador; la
   consola no tiene `insert` sobre `operators`, y hay una prueba que se lo intenta con el rol real y espera
   el `permission denied`. Un servicio que puede crear operadores es un servicio que, tomado, puede crearse uno.
3. **`cases.assigned_to` y `case_activities.actor` son claves foráneas a `operators`.** Eso es lo que
   convierte «la auditoría dice quién fue» en una restricción de Postgres y no en una convención: un caso no
   se puede asignar a alguien que no existe, y un actor inventado no entra ni por `insert` directo. Por lo
   mismo el operador se revoca y nunca se borra: la auditoría lo apunta, y borrarlo sería reescribirla.

Lo que todavía no hay es **autorización**: quien tiene sesión puede todo lo que puede la consola. No hay roles
porque todavía no hay dos cosas que haya que hacer distinto, y una columna `role` que nadie lee no autoriza nada.

**Y el caso se mueve por una función, no por un `update`.** Las seis transiciones son seis funciones
`security definer` de la base, y la consola ni siquiera tiene `update` sobre `cases` ni `insert` sobre
`case_activities`: lo único que le quedó es `execute`
([ADR 035](../docs/adr/035-el-caso-cambia-de-estado-por-una-funcion-no-por-un-update.md)). Eso no es una
preferencia de estilo. Con esos dos permisos, una máquina de estados escrita en Python es una convención:
cualquier `update cases set state = 'closed'` la salta, y nada obliga a que se escriba la fila de auditoría.
Las dos reglas que el `PLAN.md` pide para esta fase quedan así:

- **No se puede cerrar sin motivo**, porque a `closed` sólo se llega desde `resolved` y a `resolved` no se
  llega sin `resolution_code`. No hay un `if` que lo compruebe; es el grafo.
- **Ni asignado a dos personas**, porque asignar hace `select ... for update` y compara contra el dueño que
  vio la pantalla. Dos clics simultáneos se serializan y el segundo recibe un 409 —hay una prueba que abre
  las dos transacciones a la vez—.

Cada transición devuelve el caso completo, con su evidencia y su auditoría: lo que sigue a tomar un caso es
mirarlo, y una segunda petición para eso es un viaje que no hace falta.

**Y los tres números se calculan sobre el turno.** `GET /v1/indicadores` es una sola consulta y no tres, y la
ventana elige **turnos** por `started_at`, no eventos por `occurred_at`
([ADR 036](../docs/adr/036-los-indicadores-se-calculan-sobre-el-turno.md)). Un turno cuenta entero del lado en
que empezó, así que el que arranca a las 23:00 pone sus kilómetros y sus eventos juntos: cortar por
`occurred_at` partiría el numerador sin partir el denominador y la razón dejaría de significar algo. No hay
migración —la consola ya tenía `select` sobre las siete tablas que hacen falta—, y hay tres `null` que son
contrato y no hueco:

- **`per_1000km` vale `null`, no cero, cuando no hubo kilómetros monitoreados**, y sale siempre al lado de
  `coverage` ([ADR 016](../docs/adr/016-incidentes-por-mil-kilometros-monitoreados.md)). Un cero se lee como
  «no pasó nada» cuando lo que pasó es que nadie estaba mirando.
- **El tiempo de respuesta va en percentiles**, `p50_s` y `p90_s`, y sólo sobre los casos que tuvieron acuse.
  Los que nadie acusó no son un cero rapidísimo: se cuentan aparte, en `unattended`.
- **La tasa de confirmación se calcula sólo entre veredictos**, `confirmed_true` contra `false_alarm`. Los
  cinco códigos que no son veredicto salen contados aparte, porque explican el tamaño de la muestra.

Sólo son incidentes `drowsiness` y `distraction`: sumar observabilidad al numerador haría que tapar la cámara
subiera la cifra.

| Archivo | Qué resuelve |
| --- | --- |
| `ops_api/app.py` | La fábrica del servicio, y la dependencia de sesión puesta sobre el router entero |
| `ops_api/identidad.py` | La puerta: el alta, la sesión, el bloqueo por fallos y la revocación |
| `ops_api/casos.py` | La cola y el detalle: el orden, la llave de paginación, los filtros y el cursor |
| `ops_api/transiciones.py` | Las seis acciones sobre un caso: la forma de la petición y la traducción de lo que contestó la base |
| `ops_api/indicadores.py` | Los tres números: la consulta sobre el turno, las agrupaciones y los `null` que no son cero |

## El worker

```bash
uv run python -m swq_platform.worker
```

Lee el `outbox` de la misma base, no una cola aparte
([ADR 029](../docs/adr/029-el-worker-lee-el-outbox-de-la-base-no-una-cola-aparte.md)). El `outbox` ya **es**
una cola transaccional: la fila y el evento que la causó entran en el mismo `commit`, así que no hay ventana
en la que el evento esté guardado y el aviso perdido. Poner Redis al lado no agregaría esa garantía —la
reintroduciría un nivel más arriba, con dos fuentes de verdad en vez de una—.

Dos temas, y nada más:

| Tema | Qué hace el worker |
| --- | --- |
| `event_ingested` | Agrupa la detección en un caso: lo abre o lo engorda. |
| `sequence_gap` | Vuelve a mirar el rango y escribe el veredicto: `se_lleno`, `explicado` o `sin_explicar`. |

| Archivo | Qué decide |
|---|---|
| `worker/lazo.py` | El lazo: una fila por transacción con `for update skip locked`, el `savepoint` por manejador y el cursor de la pasada |
| `worker/casos.py` | De evento a caso: abrir, agregar, recalcular la severidad y anotar la auditoría |
| `worker/reglas.py` | La ventana, el tope, el escalón y los plazos; y de dónde salen (el entorno) |
| `worker/turnos.py` | De `driver_ref` a `driver_id`: resolver la referencia que la ingesta dejó puesta |
| `worker/huecos.py` | Si un hueco de `seq` tiene una falla del equipo que lo explique |
| `worker/barrido.py` | El reloj: cerrar los casos vencidos que nadie atendió, que no entran por el `outbox` |

Y una tercera cosa, que no es un tema y por eso no está en la tabla de arriba: **el barrido**
([ADR 031](../docs/adr/031-el-barrido-del-reloj-no-pasa-por-el-outbox.md)). Una fila del `outbox` la escribe
alguien en la misma transacción que hizo el efecto; que un caso venza su plazo no lo hace nadie, es algo que
deja de pasar, así que no hay autor ni transacción que encole nada. El lazo barre al arrancar y después cada
`SWQ_INTERVALO_DEL_BARRIDO_S`, con `monotonic` y no con la hora de pared, y cierra como `auto_closed` /
`expired` los casos abiertos, sin asignar y sin acuse cuyo plazo venció hace más de `SWQ_TOPE_DE_ABANDONO_MIN`
—doce horas: un cambio de turno entero sin que nadie los mirara—. Un caso vencido hace diez minutos no está
abandonado, está tarde, y eso la cola de la consola ya lo muestra con un `where`.

El cierre pasa por `swq_cerrar_caso_por_vencimiento`, una función `security definer` que crea la migración
0005 y que sólo `swq_worker` puede ejecutar. No es un rodeo: el worker no tiene `update` sobre `state`,
`resolved_at` ni `resolution_code`, y con esos tres grants podría resolver cualquier caso con cualquier
código. Postgres no sabe restringir **valores** con un `grant`, pero sí sabe adjuntar el privilegio a una
función, y el cuerpo de ésta es la restricción. Por eso `db/permisos.py` tiene un `FUNCIONES` además de las
tablas y las columnas.

Cinco decisiones de forma, que es donde se mete el error caro:

1. **Una fila por transacción, con `for update skip locked`.** Dos procesos pueden correr a la vez sin
   coordinarse y sin tocar la misma fila, y el efecto y la marca de publicada entran en el mismo `commit`:
   un proceso que muere a mitad de camino deja la fila pendiente, no a medias.
2. **El manejador corre dentro de un `savepoint`.** Si falla, su trabajo se deshace pero el `attempts++`
   queda: hace falta saber cuántas veces se intentó algo que no sale.
3. **La pasada lleva un cursor `id > :desde`.** Sin él, una fila que falla siempre es una fila que se
   reclama otra vez en el ciclo siguiente, y el lazo gira sobre ella sin tocar las que vienen detrás.
4. **Un tema sin manejador es un fallo, no un éxito.** Hoy no hay ninguno —el vocabulario tiene dos temas y
   los dos se atienden—, y la excepción queda como la red para el día que alguien agregue un tema antes de
   escribir su manejador: la fila queda pendiente y a la vista, en vez de publicarse como si alguien la
   hubiera procesado.
5. **El worker abre y agrava casos, pero no los cierra ni los asigna.** Es el reparto del ADR 024 llevado al
   rol `swq_worker`, y lo ejercitan las pruebas conectándose con él.

La regla de agrupación está en el
[ADR 030](../docs/adr/030-un-caso-por-turno-y-ventana-y-la-cantidad-sube-un-escalon.md): un caso por turno y
ventana, la ventana se mide desde el **último** evento del caso, el `tope` corta la cadena, la severidad es la
del peor evento y la cantidad la sube un escalón —nunca dos—, el plazo sale de `opened_at` y no de ahora, y
`opened_at` no se mueve hacia atrás. Un caso que escaló puede nacer vencido, y eso es información, no un bug.

Los números se ajustan por entorno —`SWQ_VENTANA_DE_AGRUPACION_MIN`, `SWQ_TOPE_DEL_CASO_MIN`,
`SWQ_EVENTOS_PARA_ESCALAR`, los tres `SWQ_SLA_*_MIN`, `SWQ_FILAS_POR_PASADA`,
`SWQ_INTERVALO_DEL_WORKER_S`, `SWQ_TOPE_DE_ABANDONO_MIN`, `SWQ_CASOS_POR_BARRIDO`,
`SWQ_INTERVALO_DEL_BARRIDO_S`— y un valor mal escrito hace fallar el arranque en vez de volver al de fábrica:
un worker que agrupa con la ventana equivocada sin avisar es peor que uno que no arranca.

## Correr las pruebas

```bash
uv run pytest platform/tests
```

No hace falta ni Docker ni un Postgres corriendo: si el entorno no trae un DSN, `tests/conftest.py` levanta un
clúster propio con `initdb` y lo apaga al terminar. Si hay uno a mano, se usa ése:

```bash
SWQ_DATABASE_SUPERUSER_URL=postgresql://postgres:postgres@localhost:5432/postgres uv run pytest platform/tests
```

**Lo que no hace nunca es saltarse las pruebas.** Si no hay Postgres ni forma de levantar uno, fallan: un
`skip` en un log verde no se distingue de un `pass`, y lo que se está probando —columnas generadas,
particiones, triggers, permisos por columna— no existe en ningún sustituto, así que una prueba contra SQLite
diría que todo está bien sobre un esquema que no es el que se despliega.

## Migraciones

```bash
cd platform
SWQ_DATABASE_SUPERUSER_URL=postgresql://... uv run alembic upgrade head
SWQ_DATABASE_SUPERUSER_URL=postgresql://... uv run alembic revision --autogenerate -m "lo que cambió"
```

Dos reglas al escribir una migración nueva:

1. **Nada de importar `swq_contracts` adentro de una migración.** Una migración tiene que producir siempre la
   misma base; una que lea el contrato de hoy produce una base distinta cuando el contrato cambie. Los valores
   van literales y congelados, y que sigan coincidiendo con el contrato lo vigila una prueba de totalidad.
2. **El `downgrade` se escribe y se prueba.** `test_subir_y_bajar_deja_la_base_como_estaba` lo corre: una
   migración sin `downgrade` que funcione es una migración que no se puede soltar cuando el despliegue sale
   mal, que es cuando hace falta.
