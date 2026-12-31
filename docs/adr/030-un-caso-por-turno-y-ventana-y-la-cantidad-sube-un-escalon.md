# ADR 030 — Un caso por turno y por ventana, y la cantidad sube un escalón de severidad

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 9 de diciembre de 2026

## Contexto

`ARQUITECTURA.md` §6 dejó la regla escrita como pendiente y con el motivo puesto: «los eventos del mismo turno
dentro de una ventana de N minutos se agrupan en un solo caso, y la severidad del caso escala con la cantidad
y el tipo. Esto es lo que evita que el despachador reciba cuarenta alertas de un conductor cansado y no
atienda ninguna. Hay que hacerlo explícito y configurable, porque es la regla que decide si la consola es
usable.»

Es la decisión más visible del producto. El sistema anterior no la tenía: `alerts` era una fila por detección,
sin estado y sin agrupación, y de ahí salía el síntoma que el ADR 001 nombra —alertas que nadie atiende—. Un
conductor con sueño no produce un evento: produce una ráfaga. Si cada evento abre un caso, la cola de la
consola se llena de cuarenta filas del mismo hecho, el despachador deja de leerla y el producto deja de servir
aunque el detector sea perfecto.

El reflejo contrario también falla. Si la ventana es generosa y el caso no tiene tope, un conductor cansado
durante un turno de ocho horas produce **un** caso que crece toda la noche y nunca se cierra: el despachador lo
toma una vez, lo resuelve, y los eventos siguientes se le pegan a un caso ya resuelto o quedan sin dónde ir.
Un caso que no termina no es un caso, es un tablero.

Y queda una tercera cosa que la frase de `ARQUITECTURA.md` dice sin definir: «la severidad escala con la
cantidad». Tres advertencias seguidas son peor que una, eso está claro. Lo que hay que decidir es cuánto peor,
porque la severidad es lo que ordena la cola.

## Opciones consideradas

| Opción | A favor | En contra |
| --- | --- | --- |
| **Mismo turno, ventana desde el último evento del caso, y un tope de duración del caso** | La ráfaga queda en un caso; el caso termina solo cuando el conductor se calma; el tope garantiza que ningún caso crezca sin fin | Dos parámetros que hay que elegir y defender; un evento que llega tarde puede caer en un caso ya cerrado y abrir uno nuevo |
| Ventana fija de reloj (todo lo de las 10:00 a las 10:10 junto) | Trivial de calcular y de explicar | Dos eventos a treinta segundos uno del otro caen en casos distintos si cruzan el minuto diez, y eso es exactamente el síntoma que la regla viene a arreglar |
| Un caso por turno | Ningún duplicado posible | Un caso por conductor por noche: no es una unidad de trabajo, no se puede cerrar y no dice cuándo pasó |
| Un caso por evento, y agrupar en la consulta de la consola | Nada que decidir en el worker; reagrupable después | El estado, el asignado y el acuse son del caso: agrupar sólo al mostrar deja cuarenta casos que alguien tiene que cerrar a mano |
| Agrupar por `episode_id` del equipo | Ya viene calculado | Es la agrupación local del aparato, para decidir si escala el pito sin conexión. No cruza equipos ni sobrevive a un reinicio, y el caso es del servidor |

## Decisión

La regla vive en `worker/reglas.py` como un valor —`ReglaDeAgrupacion`—, se lee del entorno al arrancar el
proceso y se le pasa a cada manejador. No es una constante en el cuerpo de una función: es la regla que decide
si la consola es usable, y hay que poder cambiarla por flota sin recompilar nada.

**Sólo las detecciones abren casos.** `event_kinds.is_detection` es la condición. Un latido, un `shift_start` o
una falla del equipo describen al aparato o al turno, no al conductor. Un equipo callado o una cámara tapada
sí son trabajo —`ARQUITECTURA.md` §6 dice que generan casos dirigidos al taller—, pero `cases` no tiene
ninguna columna que apunte a un equipo, así que un caso de taller hoy no tendría a qué apuntar. Queda como la
decisión siguiente, y mientras tanto un evento que no es detección se procesa y no abre nada.

**La agrupación.** Un evento entra al caso abierto del **mismo turno** cuyo último evento esté a menos de
`ventana` de él, siempre que la apertura de ese caso esté a menos de `tope` del evento nuevo. Si no hay
ninguno, se abre un caso.

- La ventana se mide **desde el último evento del caso**, no desde la apertura: así una ráfaga continua se
  queda en un caso mientras el conductor siga produciendo eventos, y el caso se cierra a la agrupación cuando
  pasan `ventana` minutos de calma.
- El `tope` es lo que impide que esa cadena crezca para siempre. Pasado el tope, el evento siguiente abre un
  caso nuevo aunque la ráfaga no se haya cortado — y dos casos consecutivos del mismo turno son, además, la
  señal de que esto no es un susto sino un turno que hay que interrumpir.
- El turno es la llave porque es la unidad que tiene dueño (ADR 014). Agrupar por equipo juntaría dos
  conductores que se relevaron en la misma cabina.

**La severidad.** El caso tiene la severidad del **peor** de sus eventos, y la cantidad la sube **un escalón,
nunca dos**: si el caso acumula `eventos_para_escalar` eventos de severidad `warning` o más, sube un nivel
sobre el peor. Dos advertencias no son una crítica; tres sí. `critical` es el techo, y un caso ya crítico no
escala más porque no hay a dónde.

**El plazo.** `sla_due_at` sale de `opened_at + sla[severidad]`, y se recalcula cuando la severidad cambia.
Un caso que escaló y cuyo plazo nuevo ya pasó **nace vencido**, y eso es correcto: el despachador necesita ver
que lleva nueve minutos sin atender algo que resultó ser crítico, no un plazo que se reinicia cada vez que la
situación empeora.

**La apertura no se mueve.** `opened_at` es del primer evento que abrió el caso. Un lote viejo que llega tarde
con un evento anterior se pega al caso si cae en la ventana, pero no corre la apertura hacia atrás: el SLA ya
corrió, y recalcularlo con una hora anterior inventaría un incumplimiento que no ocurrió.

Los valores iniciales, que son los que hay que discutir con la primera flota y no una verdad:

| Parámetro | Valor | Por qué ése |
| --- | --- | --- |
| `ventana` | 10 min | Más de eso y dos sustos separados quedan pegados; menos y una ráfaga lenta se parte en tres casos |
| `tope` | 60 min | Un caso de más de una hora ya no es un hecho, es un turno. A la hora se corta y el caso nuevo es la señal |
| `eventos_para_escalar` | 3 | Dos pueden ser el mismo bache; tres en diez minutos no |
| `sla` | 5 min crítico, 30 min advertencia, 4 h informativo | El plazo del crítico es el tiempo que tarda una llamada |

## Consecuencia

La cola de la consola tiene una fila por hecho y no una por detección, que es lo que hace que se pueda leer. El
precio es que el número de casos ya no es el número de eventos, y ninguna métrica puede confundirlos: la tasa
del ADR 016 se cuenta sobre `events`, nunca sobre `cases`.

La regla se puede cambiar, y cambiarla **no reagrupa el pasado**. Los casos viejos quedan agrupados con la
regla de su día. Es la razón por la que `case_events` es una tabla aparte y no una columna en `events`
(que es append-only): reagrupar es posible sin tocar la evidencia, pero es un trabajo explícito que alguien
tiene que correr, no un efecto de editar una variable de entorno.

Un evento que llega muy tarde —más de `ventana` después de su ráfaga, o cuando el caso ya se resolvió— abre un
caso nuevo con un `opened_at` viejo, y aparece en la cola con el plazo ya vencido. Es honesto: el hecho ocurrió
y nadie lo atendió, porque el aparato estuvo sin red. El que oculta eso es el modo de falla peor.

Un evento de detección sin `shift_id` no se puede agrupar: el turno es la llave, y `cases` no guarda el equipo,
así que un caso sin turno no se podría volver a encontrar. Se registra en el log y no abre caso. El firmware no
debería producirlo —el equipo acuña el `shift_id` al abrir el turno— y si empieza a aparecer, es un bug de
firmware con su línea de log, no un caso silenciosamente perdido.
