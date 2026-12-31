"""Qué puede hacer cada servicio contra la base. La política, no su aplicación.

Esto es a los permisos lo que `modelos.py` es a las tablas: la declaración de cómo tiene
que estar la base hoy. Quien la pone así es una migración, y la migración tiene su propia
copia literal de estos valores —congelada, como la siembra de `event_kinds`— porque una
migración que leyera este módulo produciría una base distinta cada vez que cambie la
política, y dejaría de ser historia.

La duplicación es el mecanismo, no un descuido. La prueba de totalidad compara esta
declaración contra los permisos reales de una base recién migrada: si alguien cambia la
política acá y no escribe la migración, la base migrada deja de coincidir y la prueba
falla. Es la misma trampa que `compare_metadata` le pone al modelo.

La forma de todo esto sale de una sola pregunta: **qué puede hacer cada servicio si lo
comprometen.** De ahí salen las cuatro cosas que no son obvias:

- **La consola no puede insertar en `events`.** Ni una fila. Un evento es lo que dijo un
  equipo, y si la consola pudiera escribirlo, una detección dejaría de ser evidencia de
  algo que pasó y pasaría a ser evidencia de que alguien con la consola abierta dijo que
  pasó. Es el ADR 012 vuelto permiso de Postgres: la procedencia no se sostiene con una
  columna si cualquiera puede llenarla.
- **La ingesta no puede tocar `cases`.** No lee, no escribe. Un caso es trabajo de
  personas; el puente entre un evento y un caso lo cruza el `outbox`.
- **Nadie más que la consola conoce a los operadores.** Ni la ingesta ni el worker tienen
  `select` sobre `operators`: un equipo en la carretera no tiene por qué poder enumerar al
  personal de la central, y el worker, que no le habla a nadie, menos. Y la consola tiene
  `select` sobre `operators` pero **no** `insert` ni `update`: dar de alta a alguien es un
  procedimiento con un administrador, igual que enrolar un equipo (ADR 005), no un endpoint
  de un servicio expuesto. Lo único que la consola escribe de la identidad es lo que pasa
  en cada login: los intentos fallidos, el bloqueo, y la sesión.
- **Dos `update` por columna.** La ingesta puede cerrar un turno (`ended_at`) pero no
  reasignarlo (`driver_id`), y la consola al revés. La asignación de conductor viene de la
  consola; si la ingesta pudiera cambiarla, un equipo mal configurado reescribiría a quién
  pertenece un turno ajeno.
- **El worker escribe casos y no puede tocar la evidencia.** Tiene `select` sobre `events`
  y nada más sobre `events`: su trabajo es leer lo que pasó y decidir qué hay que atender
  (ADR 030). De `cases` puede abrir y escalar, pero no resolver ni asignar —eso es trabajo
  de personas— y por eso `resolved_at` y `assigned_to` no están en sus columnas. Y es el
  único con `update (driver_id) on shifts`: resolver el `driver_ref` que el equipo mandó al
  conductor de la flota es exactamente lo que el ADR 024 le prohíbe a la ingesta, y lo que
  la consola no debería tener que hacer a mano.
- **Hay un privilegio que no está sobre una columna sino sobre una operación.** El worker
  cierra por vencimiento los casos que nadie atendió (ADR 031), y eso es escribir `state`,
  `resolved_at` y `resolution_code`: con esos tres grants podría resolver cualquier caso
  con cualquier código. Postgres no sabe restringir valores con un `grant`, así que el
  cierre va por una función `security definer` cuyo cuerpo **es** la restricción, y lo que
  se concede es `execute` sobre ella. Están en `FUNCIONES`.
- **Y la consola no escribe el caso: lo mueve.** Desde el ADR 035 no tiene `update` sobre
  `cases` ni `insert` sobre `case_activities`: las seis transiciones —asignar, soltar,
  acusar, resolver, cerrar, anotar— son funciones `security definer` que escriben su propia
  fila de auditoría con el actor que recibieron. Lo que se consigue con eso son las dos
  reglas del caso, pero como restricciones y no como validaciones: a `closed` sólo se llega
  desde `resolved` y a `resolved` no se llega sin código, así que **no se puede cerrar sin
  motivo**; y asignar bloquea la fila y compara contra el dueño que vio la pantalla, así que
  **no queda asignado a dos personas** ni con dos clics simultáneos. Si alguien se lleva las
  credenciales de la consola, lo peor que le puede hacer a un caso es lo que le puede hacer
  un operador: moverlo dejando su nombre en cada paso.
"""

INGESTA = "swq_ingest"
CONSOLA = "swq_console"
WORKER = "swq_worker"
ROLES = (INGESTA, CONSOLA, WORKER)

SECUENCIAS: dict[str, tuple[str, ...]] = {
    INGESTA: ("unknown_events_id_seq", "outbox_id_seq"),
    CONSOLA: (),
    WORKER: ("case_activities_id_seq",),
}
"""Qué secuencias puede usar cada rol, que es un permiso aparte del de la tabla: un `id`
`bigserial` se llena con un `nextval`, y sin `usage` sobre la secuencia el `insert` falla
aunque la tabla esté concedida.

Era una sola tupla para la ingesta y la consola —las tres secuencias para los dos— hasta el
ADR 035. Decía de más en los dos casos: la ingesta nunca insertó en `case_activities`, y la
consola dejó de hacerlo cuando las transiciones pasaron a ser funciones. La consola no
inserta hoy en ninguna tabla con secuencia, y por eso su tupla está vacía en vez de no
estar: una tupla vacía es una afirmación, y la prueba de totalidad la verifica."""

FUNCIONES: dict[str, tuple[str, ...]] = {
    "swq_cerrar_caso_por_vencimiento(uuid, timestamp with time zone)": (WORKER,),
    "swq_asignar_caso(uuid, text, text, text, text)": (CONSOLA,),
    "swq_soltar_caso(uuid, text, text)": (CONSOLA,),
    "swq_acusar_caso(uuid, text, text)": (CONSOLA,),
    "swq_resolver_caso(uuid, text, text, text, text)": (CONSOLA,),
    "swq_cerrar_caso(uuid, text, text)": (CONSOLA,),
    "swq_anotar_caso(uuid, text, text)": (CONSOLA,),
}
"""Quién puede ejecutar qué. Una función `security definer` corre con los privilegios de
quien la creó, así que el `execute` es el privilegio entero: lo que no está acá no lo tiene
nadie, y la migración se lo quita a `public`, que lo recibe por omisión."""

PERMISOS: dict[str, dict[str, tuple[str, ...]]] = {
    INGESTA: {
        "devices": ("select",),
        "device_credentials": ("select",),
        "device_tokens": ("select", "insert"),
        "vehicles": ("select",),
        "drivers": ("select",),
        "event_kinds": ("select",),
        "shifts": ("select", "insert", "update"),
        "trips": ("select", "insert", "update"),
        "events": ("select", "insert"),
        "unknown_events": ("select", "insert"),
        "telemetry_samples": ("insert",),
        "device_health": ("select", "insert", "update"),
        "outbox": ("select", "insert", "update"),
    },
    CONSOLA: {
        "operators": ("select",),
        "operator_credentials": ("select", "update"),
        "operator_sessions": ("select", "insert", "update"),
        "devices": ("select", "insert", "update"),
        "vehicles": ("select", "insert", "update"),
        "drivers": ("select", "insert", "update"),
        "event_kinds": ("select",),
        "shifts": ("select", "update"),
        "trips": ("select",),
        "events": ("select",),
        "unknown_events": ("select",),
        "telemetry_samples": ("select",),
        "device_health": ("select",),
        "cases": ("select",),
        "case_events": ("select",),
        "case_activities": ("select",),
        "outbox": ("select",),
    },
    WORKER: {
        "devices": ("select",),
        "drivers": ("select",),
        "event_kinds": ("select",),
        "shifts": ("select", "update"),
        "trips": ("select",),
        "events": ("select",),
        "cases": ("select", "insert", "update"),
        "case_events": ("select", "insert"),
        "case_activities": ("select", "insert"),
        "outbox": ("select", "update"),
    },
}
"""Rol, tabla y acciones. Lo que no está acá no está concedido, y la prueba de permisos
verifica justamente eso: no que lo concedido esté, sino que **nada más** esté."""

COLUMNAS_ACTUALIZABLES: dict[tuple[str, str], tuple[str, ...]] = {
    (INGESTA, "shifts"): ("ended_at", "end_reason"),
    (INGESTA, "trips"): (
        "ended_at",
        "distance_km",
        "monitored_distance_km",
        "duration_s",
        "odometer_end_km",
    ),
    (CONSOLA, "operator_credentials"): ("failed_attempts", "locked_until"),
    (CONSOLA, "operator_sessions"): ("revoked_at",),
    (CONSOLA, "shifts"): ("driver_id", "driver_ref", "identification_method"),
    (WORKER, "shifts"): ("driver_id",),
    (WORKER, "cases"): ("severity", "sla_due_at"),
    (WORKER, "outbox"): ("published_at", "attempts", "payload"),
}
"""`update` restringido a estas columnas. Lo que tiene `update` en `PERMISOS` y no aparece
acá se concede sobre la tabla entera.

El `payload` del `outbox` está en la lista del worker a propósito: un aviso de hueco se
verifica al procesarlo —el hueco se pudo llenar con un lote que llegó tarde— y el veredicto
se escribe en el payload de la fila, así que «cuántos huecos se explicaron esta semana» es
una consulta. Es una fila de cola, no evidencia: `events` no se puede tocar ni con `update`
sobre la tabla entera, porque el worker no tiene `update` sobre `events` en absoluto."""

COLUMNAS_INSERTABLES: dict[tuple[str, str], tuple[str, ...]] = {
    (INGESTA, "shifts"): (
        "id",
        "device_id",
        "driver_ref",
        "identification_method",
        "started_at",
        "ended_at",
        "end_reason",
    ),
    (WORKER, "cases"): (
        "id",
        "opened_at",
        "state",
        "severity",
        "shift_id",
        "trip_id",
        "sla_due_at",
    ),
}
"""La ingesta crea el turno que el equipo abrió, pero no decide de quién es: `driver_id` no
está en la lista.

Y un caso nace abierto y sin dueño: el worker no puede nacerlo asignado (`assigned_to`) ni
resuelto (`resolved_at`), ni acusado (`acknowledged_at`), ni con un motivo de cierre. Un
caso que nace cerrado es un caso que nadie atendió y que no se cuenta como tal."""
