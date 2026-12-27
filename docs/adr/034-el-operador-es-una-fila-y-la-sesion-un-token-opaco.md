# ADR 034 — El operador es una fila de la base, y su sesión un token opaco

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 27 de diciembre de 2026

## Contexto

El ADR 033 dejó a `ops-api` negándose a arrancar en producción porque no tenía autenticación, y dijo que
la guarda era temporal. Esto es lo que la levanta.

Hay dos preguntas adentro, y conviene separarlas porque tienen respuestas de distinta naturaleza:

1. **Cómo se verifica que quien pide es quien dice.** El `PLAN.md` la daba por contestada: «autenticación
   de usuarios delegada al Postgres administrado; `shared/auth.py` ya valida esos tokens». Esa frase
   viene del sistema anterior, donde el Postgres administrado era Supabase y el que emitía los tokens era
   GoTrue. El ADR 004 eligió «Postgres administrado» sin casarse con un proveedor —Neon, Supabase Cloud o
   RDS—, así que delegar la autenticación al proveedor es, en realidad, elegir el proveedor: en RDS no hay
   a quién delegarle nada.

2. **Quién es el actor de cada cosa que se hace con un caso.** Hoy `cases.assigned_to` es un `varchar(80)`
   suelto y `case_activities.actor` también. Un caso se puede asignar a `ana`, a `despachador@flota` o a
   ochenta espacios, y las tres cosas son igual de válidas para la base. La auditoría append-only del caso
   —que es append-only justamente para que nadie pueda reescribir quién hizo qué— apunta a cadenas de
   texto que nadie garantiza que correspondan a una persona.

La segunda pregunta es la que vuelve urgente a la primera. La fase 3 todavía debe la máquina de estados
del caso: tomar, acusar, resolver con motivo, cerrar. Cada una de esas transiciones escribe una fila de
auditoría con un actor, y no hay de dónde sacarlo. Escribir las transiciones antes que la puerta
significaría que el cliente afirma quién es, que es exactamente el agujero que tenía el sistema anterior
con la llave pública de Supabase y que el ADR 005 cerró del lado de la ingesta: **la atribución sale del
sujeto de la credencial y nunca del payload.**

Y hay una diferencia con la credencial del equipo que cambia el diseño: el secreto de un equipo son 256
bits que acuñó el servidor, y una contraseña la eligió una persona. Contra 256 bits aleatorios no hay
diccionario que probar; contra `Flota2026!` sí.

## Opciones consideradas

**Delegar en el proveedor de Postgres, como decía el plan.** Supabase Auth o Neon Auth emiten un JWT, y
`ops-api` lo valida con la llave pública del proveedor. No hay tabla de usuarios, no hay contraseñas que
guardar, no hay recuperación de clave que escribir, y llega gratis el correo de «olvidé mi contraseña».
Es menos código que cualquier otra opción y es lo que casi todo el mundo hace.

Dos cosas lo descartan. La primera es que ata el proyecto a un proveedor en la capa que menos se puede
cambiar: migrar de Supabase a RDS deja de ser un `pg_dump` y pasa a ser reescribir la autenticación y
reenrolar a todo el mundo. El ADR 004 eligió Postgres administrado precisamente para no depender de nadie
más que de Postgres. La segunda es que un JWT firmado no se puede revocar antes de que venza sin agregar
de todas formas una lista de revocación consultada contra la base, que es la mitad del trabajo que esta
opción decía ahorrar, y es el motivo por el que el ADR 027 eligió un token opaco para los equipos.

**Autenticación de Postgres: un rol de login por operador.** Es tentador, porque la base ya es el lugar
donde viven los permisos. Pero el ADR 024 puso los privilegios **por servicio** —`swq_ingest`,
`swq_console`, `swq_worker`—, que es lo que permite razonar sobre «qué puede hacer este servicio si lo
comprometen». Un rol por persona rompe eso: el pool de conexiones deja de poder compartirse, cada alta es
un `create role` en producción, y revocar a alguien se vuelve una operación de administración de base de
datos. La identidad de un operador no es un privilegio de Postgres: es un dato.

**Un rol en la tabla desde el principio.** Agregarle `role` a `operators` con `operator`, `supervisor` y
`admin`, para no tener que migrar después. Se descarta: no hay ninguna pantalla que hoy consulte ese
valor, y una columna que nadie consulta no autoriza nada. Lo único que hace es dar la sensación de que la
pregunta está contestada, que es peor que la ausencia, porque la ausencia se ve.

**Lo que se decidió: la misma forma que el equipo, con las diferencias que impone una persona.** Tres
tablas —`operators`, `operator_credentials`, `operator_sessions`— con la forma de las del ADR 003, y un
token opaco verificado contra la base como el del ADR 027.

## Decisión

**El operador es una fila de `operators`, y `operator_id` es su nombre de entrada.** No un serial: es lo
que queda escrito en la auditoría de cada caso, y una auditoría que dice `7` necesita un `join` para
significar algo. `cases.assigned_to` y `case_activities.actor` pasan a ser llaves foráneas a esa columna,
que es la mitad del criterio de salida de la fase 3 —«un caso no se puede dejar asignado a dos personas,
ni a ninguna»— hecha restricción en vez de `if`. Un operador se **revoca**, nunca se borra: su rastro en
la auditoría es la evidencia de quién atendió qué.

**La contraseña vive en `operator_credentials`, aparte**, con el hash de scrypt y sus parámetros adentro.
Aparte por lo mismo que la del equipo: un `select *` sobre la tabla de personas nunca debe devolver un
hash. Hoy el mismo rol lee las dos tablas, porque la consola es la que verifica; la separación es lo que
permite mover el login a su propio rol el día que haga falta sin tocar ninguna pantalla.

**La credencial se bloquea después de diez intentos fallidos, durante quince minutos, y el bloqueo se
libera solo.** Es la parte que la credencial de un equipo no necesita. Se bloquea la credencial y no la
dirección de origen, porque la dirección se cambia y la persona no. Se libera sola porque a las tres de
la mañana no hay administrador que la desbloquee, y un bloqueo que sólo un administrador levanta es el
atacante consiguiendo lo que buscaba por otro camino. **No se cuentan los intentos de una credencial ya
bloqueada**: contarlos dejaría que quien provocó el bloqueo lo sostenga para siempre sin acertar nunca
una contraseña. Y el contador se escribe en una transacción propia, porque la petición termina en 401 y
un contador que se deshace junto con el intento no cuenta nada.

**La sesión dura doce horas —un turno— y se puede cerrar.** Más corto obliga a escribir la contraseña en
mitad de la noche con la cola llena, que es la situación en la que nadie quiere hacerlo; más largo
convierte un computador compartido en una sesión permanente. Cerrar sesión revoca esa fila y ninguna
otra: la misma persona en dos computadores sale de uno sin salir del otro.

**La dependencia de sesión va sobre el enrutador de casos, no endpoint por endpoint**, y hay una prueba
que recorre la aplicación exigiéndola en todo lo que no sea la puerta misma o la salud del proceso. Es la
diferencia entre una regla y una costumbre: el endpoint que se escriba mañana no depende de que alguien
se acuerde.

**Dar de alta a un operador no es un endpoint.** `swq_console` no tiene `insert` sobre `operators`: sólo
`select`. El alta es un procedimiento con un administrador, igual que enrolar un equipo (ADR 005), y una
clave en una migración es una clave en el repositorio.

**Y el módulo quedó en `ops_api/identidad.py`, no en `shared/auth.py`.** El plan y el ADR 033 lo nombraban
así por herencia del backend anterior. El operador no existe para la ingesta ni para el worker —ninguno de
los dos tiene siquiera `select` sobre `operators`—, así que vive junto al único servicio que lo usa, en
simetría exacta con `ingest_api/identidad.py`. Lo que sí se mudó a `shared/` es `secretos.py`: cómo se
guarda y se verifica un secreto, que ahora tiene dos usuarios y no puede tener dos implementaciones, una
que se endurece y otra que se queda.

## Consecuencia

La guarda del ADR 033 se va, y `ops-api` arranca en producción. Lo que la reemplaza no es una promesa en
un README: es la dependencia del enrutador, el 401 sin cabecera y la prueba que recorre las rutas.

Las transiciones del caso quedan desbloqueadas. Ahora hay un actor que no lo afirma el cliente, y la
auditoría del caso puede apuntar a alguien que existe. Eso es lo siguiente, y es lo que la fase 3 debe.

**Lo que esto no es:** autorización. Un operador autenticado ve y atiende todo lo que la consola ve y
atiende, y «autenticado» no es «autorizado para ver esta flota». Es correcto para una flota y deja de
serlo para dos; ese día es una decisión con su propio ADR, y hasta entonces no hay una columna de rol
fingiendo que está resuelto.

**Lo que esto cuesta, dicho con todas las letras:**

- **Hay contraseñas que administrar**, y eso es trabajo que la opción delegada no tenía: no hay
  recuperación por correo, así que una contraseña perdida se resuelve con un administrador rotándola. Para
  una central con un puñado de operadores es más barato que un proveedor de identidad; el día que sean
  cien, esta decisión se vuelve a mirar.
- **Un bloqueo es una denegación de servicio barata.** Quien conozca un `operator_id` puede dejar a esa
  persona quince minutos afuera, diez intentos a la vez. Está medido: es más barato que dejar adivinar sin
  límite, y la alternativa —demora creciente en vez de bloqueo— se puede adoptar después sin cambiar nada
  de lo demás.
- **La migración 0006 toca datos.** Las dos llaves foráneas obligan a limpiar lo que no corresponda a
  ningún operador: los actores de la auditoría se dan de alta como operadores revocados —existieron,
  hicieron algo, no pueden volver a entrar— porque esa tabla no acepta `update`, y los casos asignados a
  alguien que no existe quedan sin asignar, con la constancia escrita en la auditoría del caso. Sobre la
  base de hoy no hay nada que limpiar; sobre una base con historia, eso se nota.
- **No hay segundo factor.** Para una consola interna con una flota es una decisión defendible; para una
  consola que ve la ubicación y el estado de atención de personas que manejan, es la primera cosa que hay
  que agregar cuando haya algo que proteger de verdad.
