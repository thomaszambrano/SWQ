# Registro de decisiones (ADR)

Un archivo por decisión no obvia: contexto, opciones consideradas, decisión y consecuencia. Media página.

Sirven para saber **por qué**, no solo qué. Se numeran y no se borran: una decisión revertida se marca como
reemplazada por la nueva.

## La regla

**Toda decisión no obvia agrega un ADR, en la misma sesión en que se toma.** Una decisión es no obvia si
alguien con criterio podría haber elegido otra cosa, o si el motivo no se puede reconstruir leyendo el
código. Lo que se pierde no es la decisión —esa queda en el código— sino la opción que se descartó y por qué,
y eso es justo lo que alguien va a querer saber antes de revertirla.

El lugar donde las decisiones se pierden es `ESTADO.md`, que se reescribe cada sesión. Un ADR no se vuelve a
tocar. `tests/test_adr.py` comprueba que la numeración no tenga huecos, que cada archivo tenga sus cuatro
secciones, que el índice de abajo esté completo y que no haya referencias a un ADR que no existe.

Para escribir uno: copiar [PLANTILLA.md](PLANTILLA.md).

## Índice

| ADR | Decisión | Fecha |
|---|---|---|
| [001](001-el-caso-es-la-unidad-del-producto.md) | El caso, no la alerta, es la unidad del producto | 24 nov 2026 |
| [002](002-equipo-android-nativo-no-webview.md) | Equipo Android nativo en Kotlin, no WebView | 24 nov 2026 |
| [003](003-backend-en-python-con-fastapi.md) | Backend en Python con FastAPI, no en TypeScript | 24 nov 2026 |
| [004](004-postgres-administrado-como-unica-base.md) | Un solo Postgres administrado como base | 24 nov 2026 |
| [005](005-la-identidad-en-la-ingesta-es-del-equipo.md) | La identidad en la ingesta es del equipo, no del usuario | 24 nov 2026 |
| [006](006-contrato-de-eventos-con-pydantic-como-fuente.md) | El contrato de eventos tiene a Pydantic como fuente única | 3 dic 2026 |
| [007](007-telemetria-a-1-hz-solo-alrededor-de-los-eventos.md) | Telemetría a 1 Hz solo alrededor de los eventos | 24 nov 2026 |
| [008](008-el-arnes-de-validacion-va-antes-que-el-detector.md) | El arnés de validación se construye antes que el detector | 24 nov 2026 |
| [009](009-metricas-publicas-en-vez-de-un-puntaje-propio.md) | Métricas públicas (PERCLOS, KSS) en vez de un puntaje propio | 24 nov 2026 |
| [010](010-https-por-lotes-ahora-mqtt-despues.md) | HTTPS por lotes ahora, MQTT cuando haya volumen | 24 nov 2026 |
| [011](011-sse-desde-ops-api-en-vez-de-suscripcion-a-la-base.md) | Tiempo real por SSE desde ops-api, no por suscripción a la base | 24 nov 2026 |
| [012](012-el-mvp-se-construye-con-simulador.md) | El MVP se construye con un simulador de equipo, sin esperar hardware | 24 nov 2026 |
| [013](013-taxonomia-v1-y-tres-contratos-separados.md) | Taxonomía v1: 17 tipos en 6 familias, y tres contratos separados | 3 dic 2026 |
| [014](014-el-sobre-lleva-shift-id-no-driver-id.md) | El sobre del evento lleva `shift_id`, no `driver_id` | 3 dic 2026 |
| [015](015-la-licencia-se-verifica-en-los-pesos.md) | La licencia de un modelo se verifica en los pesos, no en el repositorio | 3 dic 2026 |
| [016](016-incidentes-por-mil-kilometros-monitoreados.md) | Incidentes por 1.000 km monitoreados, nunca sin su cobertura | 3 dic 2026 |
| [017](017-equipo-con-soc-qualcomm-y-camara-en-mipi.md) | El equipo lleva SoC Qualcomm y la cámara IR en el bus MIPI, no por USB | 3 dic 2026 |
| [018](018-un-peso-sin-licencia-declarada-no-se-embarca.md) | Un peso sin licencia declarada no se embarca, y la del dato de entrenamiento no se hereda | 3 dic 2026 |
| [019](019-la-regla-de-emparejamiento-es-la-metrica.md) | La regla de emparejamiento es la métrica: uno a uno y tres resultados | 3 dic 2026 |
| [020](020-un-outbox-lleno-descarta-por-clase-y-nunca-en-silencio.md) | Un outbox lleno descarta por clase, y nunca en silencio | 3 dic 2026 |
| [021](021-el-banco-importa-al-equipo-nunca-al-reves.md) | El banco importa al equipo simulado, y el equipo no sabe que lo están midiendo | 3 dic 2026 |
| [022](022-el-etiquetador-marca-lo-observado-no-lo-inferido.md) | El etiquetador marca lo observado; lo inferido entra por otra puerta | 3 dic 2026 |
| [023](023-el-sobre-en-columnas-el-payload-en-jsonb.md) | El sobre en columnas, el payload en `jsonb`, y lo que la consola filtra en columnas generadas | 4 dic 2026 |
| [024](024-la-base-impone-la-procedencia-no-el-codigo.md) | La procedencia la impone la base: la consola no puede insertar un evento | 4 dic 2026 |
| [025](025-los-endpoints-son-sincronos-y-corren-en-el-pool-de-hilos.md) | Los endpoints son síncronos y corren en el pool de hilos, no `async` sobre un driver bloqueante | 8 dic 2026 |
| [026](026-los-errores-salen-en-problem-json-con-un-urn-estable.md) | Los errores salen en `problem+json` con un URN estable, y nunca reflejan la entrada | 8 dic 2026 |
| [027](027-el-token-del-equipo-es-opaco-y-se-verifica-contra-la-base.md) | El token del equipo es opaco y se verifica contra la base, no un JWT | 9 dic 2026 |
| [028](028-el-lote-se-acepta-por-evento-y-el-rechazo-es-explicito.md) | El lote se acepta por evento, y un rechazo definitivo se dice explícito | 9 dic 2026 |
| [029](029-el-worker-lee-el-outbox-de-la-base-no-una-cola-aparte.md) | El worker lee el outbox de la base con `skip locked`, no una cola aparte | 9 dic 2026 |
| [030](030-un-caso-por-turno-y-ventana-y-la-cantidad-sube-un-escalon.md) | Un caso por turno y por ventana, y la cantidad sube un escalón de severidad | 9 dic 2026 |
| [031](031-el-barrido-del-reloj-no-pasa-por-el-outbox.md) | El barrido del reloj no pasa por el outbox, y el equipo callado no es un aviso | 25 dic 2026 |
| [032](032-la-cola-ordena-por-severidad-y-pagina-por-llave.md) | La cola ordena por severidad y pagina por llave, no por desplazamiento | 25 dic 2026 |
| [033](033-la-consola-sin-autenticacion-no-arranca-en-produccion.md) | La consola sin autenticación no arranca en producción | 25 dic 2026 |
| [034](034-el-operador-es-una-fila-y-la-sesion-un-token-opaco.md) | El operador es una fila de la base, y su sesión un token opaco | 27 dic 2026 |
| [035](035-el-caso-cambia-de-estado-por-una-funcion-no-por-un-update.md) | El caso cambia de estado por una función, no por un update | 27 dic 2026 |
| [036](036-los-indicadores-se-calculan-sobre-el-turno.md) | Los indicadores se calculan sobre el turno | 27 dic 2026 |
| [037](037-la-consola-no-le-habla-a-ops-api-desde-el-navegador.md) | La consola no le habla a `ops-api` desde el navegador | 31 dic 2026 |

Los doce primeros son las decisiones que ya estaban tomadas cuando se escribió el plan y vivían sólo en
`ARQUITECTURA.md` y `ESTADO.md`. Del 013 al 016 salieron al construir el contrato de eventos,
y son las que alguien va a querer cuestionar. El 017 salió de investigar el hardware, y el 018 de aplicar
la regla del 015 a los dos modelos candidatos: uno la pasó y el otro no. El 019 salió de escribir el arnés
del 008: la regla con la que se emparejan eventos y episodios decide más sobre las cifras que el detector
mismo, así que no podía quedarse como una constante en el código. El 020 salió de construir el simulador
del 012: `ARQUITECTURA.md` ya decía que un outbox lleno descarta telemetría antes que eventos, y faltaba
decidir qué descarta cuando lo que sobra son eventos. El 021 salió de conectar esas dos piezas —el arnés del
008 y el simulador del 012— y es la decisión de en qué dirección va la dependencia entre quien mide y quien
es medido. El 022 salió de escribir el criterio de etiquetado: tres de los cuatro tipos de episodio de
referencia no son cosas que alguien vea, sino conclusiones, y marcarlas a ojo hubiera puesto la intuición
del etiquetador debajo de todas las cifras. El 023 y el 024 salieron de escribir el esquema de datos: el
primero decide dónde vive la parte del evento que cambia entre los diecisiete tipos, y el segundo convierte
la procedencia del 012 —que hasta ahora era una columna y disciplina— en permisos de Postgres que no dependen
de que el código se porte bien.

El 025 y el 026 salieron de escribir el andamiaje común de los servicios. Los dos documentan una trampa que no
produce ningún error: el primero, que un `async def` con una consulta bloqueante adentro funciona en pruebas y
detiene el proceso entero bajo carga; el segundo, que un mensaje de error en texto libre convierte cada
corrección de redacción en un cambio de comportamiento del firmware instalado.

El 027 y el 028 salieron de escribir la ingesta misma, y los dos deciden cuánto tarda una mala noticia en
surtir efecto. El 027 cambia una consulta por petición por que revocar un equipo robado valga desde la
petición siguiente, en vez de desde que venza su token. El 028 sale del borde del 020: su regla de que lo que no
se confirma vuelve a la cola supone que todo lo no confirmado algún día entra, y un evento que un bug de
firmware dejó inválido no entra nunca, así que había que decirle al equipo que lo borre.

El 029 y el 030 salieron de escribir el worker, y los dos corrigen algo que `ARQUITECTURA.md` había dejado a
medias. El 029 descarta la cola con Redis que §4.3 recomendaba: el outbox de la base, que §4.4 pedía en la
misma página, ya es una cola transaccional, y poner Redis encima reintroduce un nivel más arriba la ventana de
pérdida que el outbox existe para cerrar. El 030 define la regla que §6 dejó escrita como pendiente —cuándo dos
eventos son el mismo caso— y que decide si la cola de la consola se puede leer; es la decisión más visible del
producto y la que hay que discutir con la primera flota.

El 031 salió de ir a escribir los dos manejadores que le faltaban al 029 y descubrir que no había nada que
escribir: a `case_sla_due` y a `device_silent` los dispara el paso del tiempo, y una fila del outbox la escribe
alguien en la misma transacción que hizo el efecto. A las 10:05 nadie abre una conexión y sin embargo el caso
crítico de las 10:00 ya venció; el hecho no tiene autor. Los dos temas salen del vocabulario, el vencimiento
pasa a ser un barrido periódico del mismo proceso, y el equipo callado deja de producir nada —cerrarle el turno
por silencio pelearía contra el outbox offline del 020, donde dos horas en modo avión se ven exactamente igual
que un equipo muerto—. De paso aparece la tercera forma del permiso: ni tabla ni columna sino **operación**, una
función `security definer` cuyo cuerpo es la restricción que un `grant` no sabe expresar.

El 032 y el 033 salieron los dos de escribir el primer endpoint de `ops-api`, y son las dos mitades de la misma
pantalla. El 032 contesta las dos preguntas que «ordenada por severidad y SLA» escondía: cuál de los dos manda
—la severidad, porque el plazo mide una promesa nuestra y la severidad mide lo que le puede pasar a alguien a 90
km/h— y cómo se recorre una lista que se mueve mientras alguien la trabaja, que es por llave y no por
desplazamiento. El 033 es lo que apareció al mirar esa pantalla terminada y notar que no pedía contraseña: la
autenticación es de la fase 4 y eso está bien como orden de trabajo, pero un servicio que arranca y funciona es
un servicio que alguien despliega, así que la fábrica se niega a armarlo en producción. No protege contra un
atacante —protege contra la omisión, que es la amenaza de verdad—, y es la primera vez en este registro que una
decisión se hace cumplir haciendo que el proceso no levante.

El 034 es el que levanta esa guarda, y salió de ir a escribir las transiciones del caso y chocar con que no
había de dónde sacar el actor. Son dos preguntas en una: cómo se verifica quién pide, y quién es el que queda
escrito en la auditoría. La segunda es la que decide, y la contesta una llave foránea: `cases.assigned_to` y
`case_activities.actor` dejan de ser texto libre y apuntan a una fila de `operators`. La primera descarta lo
que el `PLAN.md` daba por resuelto —delegar la autenticación al Postgres administrado—, porque el ADR 004
eligió Postgres administrado sin casarse con un proveedor y delegarle la identidad es elegirlo: en RDS no hay
a quién delegarle nada. Queda la misma forma del ADR 027, con las diferencias que impone que del otro lado
haya una persona y no un camión: la contraseña la eligió alguien, así que la credencial se bloquea; la sesión
dura un turno, no una hora; y se puede cerrar sin revocar a nadie.

El 035 es el que usa la puerta que abrió el 034, y la pregunta que contesta no es cuáles son los estados del
caso —eso está en la base desde la primera migración— sino dónde viven las dos reglas que el `PLAN.md` pide:
que un caso no se cierre sin motivo y que no quede asignado a dos personas. En Python serían dos `if`, y la
consola tiene `update` sobre nueve columnas de `cases`, así que cualquier `update` directo los saltaría y
con `insert` sobre `case_activities` podría además escribir una auditoría que no corresponde a nada. La
decisión es la forma del 031 repetida seis veces: cada transición es una función `security definer` que
escribe su propia fila de auditoría con el actor que recibió, y la consola se queda con `select` y nada más
sobre el caso. «No se puede cerrar sin motivo» deja de ser una validación y pasa a ser el grafo —a `closed`
sólo se llega desde `resolved`, y a `resolved` no se llega sin código—, y «ni asignado a dos personas» deja
de ser una frase y pasa a ser un `select ... for update` que compara contra el dueño que la pantalla vio.

El 036 cierra la fase 3 y es el único de este tramo que no agrega una migración: los tres números que el
`PLAN.md` pide ya estaban en la base, y lo que faltaba era decidir sobre qué población se dividen. La pregunta
la obliga el turno nocturno —el que arranca a las 23:00 reparte sus eventos entre dos días y sus viajes
también, cada tabla por una columna distinta—, y la respuesta es tomar el turno como unidad y contarlo entero
del lado en que empezó, para que numerador y denominador salgan siempre del mismo conjunto. Las otras tres
decisiones son de honestidad y no de cálculo: la tasa del ADR 016 no viaja nunca sin su cobertura y vale `null`
—no cero— cuando no hubo kilómetros que dividir; el tiempo de respuesta va en percentiles, porque un promedio
con un caso de catorce horas adentro dice un número que no le pasó a nadie; y la tasa de confirmación se
calcula sólo entre veredictos, porque un caso vencido no es una opinión sobre el detector.

El 037 es el de la pantalla, y la pregunta que contesta es dónde vive el token que el 034 emitió. En el
navegador vale lo que vale el script menos cuidadoso que cargue la página, así que no entra ahí: la consola
le habla a `ops-api` sólo desde el servidor, el token queda en una cookie `httpOnly` que ningún script lee, y
la guarda es `import "server-only"` —el empaquetador falla, no un revisor atento—. De paso resuelve la copia:
los tipos del JSON se escriben a mano y una prueba de Python los compara campo por campo contra los modelos
de Pydantic, que es como se encontró que la consola había inventado dos severidades que el contrato no tiene.
Lo demás son decisiones de pantalla con la misma lógica: los filtros viven en la URL, de modo que una cola se
pueda pegar en un chat; el color se reserva a las severidades y al vencimiento, porque una pantalla donde
todo tiene color no señala nada; y la ventana de los indicadores se elige entre presets, porque un
`datetime-local` entrega un instante sin zona, que no es un instante.
