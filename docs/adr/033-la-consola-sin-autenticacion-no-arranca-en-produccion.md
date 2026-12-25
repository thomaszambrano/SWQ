# ADR 033 — La consola sin autenticación no arranca en producción

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 25 de diciembre de 2026

## Contexto

`ops-api` ya sirve la cola de casos y el detalle de cada uno, con el `device_id`, la placa del vehículo y
el nombre del conductor. No tiene autenticación: el `PLAN.md` la pone en la fase 4, delegada al Postgres
administrado, con un `shared/auth.py` que todavía no existe y que no tiene ADR.

Eso es correcto como orden de trabajo —las transiciones del caso necesitan saber quién es el actor, y
hasta que haya de dónde sacarlo no se pueden escribir— y es un agujero del tamaño de la flota entera como
estado de un servicio. `ingest-api` nació autenticado porque del otro lado había aparatos ajenos y eso
era evidente. Acá del otro lado hay operadores de una central, que son de confianza, y la ausencia de
puerta se nota mucho menos: todo funciona, las pruebas pasan, la pantalla carga.

El problema no es que falte la autenticación. Es que **un servicio que arranca y funciona es un servicio
que alguien despliega.** Un `uvicorn --factory swq_platform.ops_api:crear` detrás de un dominio, un
`SWQ_ENTORNO=produccion` puesto para que no se publique `/docs`, y lo que queda expuesto es la cola de
casos de la flota entera —con nombres de conductores, placas, rutas y la evidencia de cada detección—
para quien encuentre el puerto. Nadie decidió eso: se llega ahí por omisión, que es como se llega a casi
todas las fugas.

Y es exactamente el tipo de omisión que no se descubre sola. No hay un error, no hay una página en
blanco, no hay un log que llame la atención. Se descubre el día que alguien pregunta «¿y esto pide
contraseña?».

## Opciones consideradas

**Documentarlo y confiar.** Un párrafo en el README y una línea en `ESTADO.md`. Es lo que hace casi todo
el mundo, y es lo que el sistema anterior hizo con su `.env` en el repositorio: la documentación de un
riesgo no es una mitigación del riesgo, y este proyecto ya tiene una prueba —`tests/test_adr.py`— puesta
precisamente porque «una regla declarada en un README y no comprobada dura hasta la primera semana con
prisa».

**Una autenticación provisional.** Un token fijo en una variable de entorno, o un `X-Operador` que el
cliente manda y el servidor cree. Lo descartamos por lo que haría con la auditoría: cada transición
escribe una fila en `case_activities` con un actor, y un actor que el cliente afirma es un actor
inventado. Una auditoría con actores inventados es peor que no tener auditoría, porque parece que
contesta la pregunta. Además, nada se queda tan quieto como lo provisional que funciona.

**Que el servicio no arranque en producción.** La fábrica mira el entorno y, si es producción, levanta en
vez de devolver una aplicación. No protege contra nada técnico —quien quiera puede poner
`SWQ_ENTORNO=desarrollo`— y no pretende: protege contra la omisión, que es la amenaza real. Pasar de
«funcionó por accidente» a «alguien tuvo que mentirle al entorno a propósito» es toda la diferencia.

**No escribir `ops-api` hasta tener la autenticación.** Es la opción honesta por la vía larga, y la
descartamos porque la cola y la autenticación son independientes: el `order by`, la llave de paginación y
los filtros se diseñan y se prueban igual con puerta o sin ella, y tenerlos escritos es lo que permite
que la fase 4 sea sólo la puerta.

## Decisión

**`ops_api.crear()` levanta `ConsolaSinAutenticacion` cuando el entorno es producción.** Falla al armar
la aplicación, no en la primera petición: un proceso que no levanta se nota en el primer despliegue, que
es cuando cuesta barato, y una petición que falla se nota cuando ya hay alguien esperando que funcione.
El mensaje dice por qué, nombra la fase 4 y `shared/auth.py`, y remite a este ADR.

**La excepción es temporal y se quita en una línea** el día que la autenticación exista. No lleva una
bandera de configuración para desactivarla: una bandera que apaga una guarda de seguridad es la guarda
que se apaga.

**Las transiciones del caso —tomar, reconocer, cerrar con motivo— no se escriben hasta entonces.** No por
disciplina abstracta: porque cada una necesita un actor y hoy no hay de dónde sacarlo.

`ingest-api` no cambia. Los equipos sí se autentican (ADR 005, ADR 027), así que su fábrica no tiene por
qué negarse a nada.

## Consecuencia

Hoy `ops-api` corre en desarrollo y en pruebas, y no corre en producción. Eso es una funcionalidad
incompleta declarada como tal en el único lugar donde no se puede ignorar: el arranque del proceso.

La consecuencia incómoda es que la fase 4 no puede empezar por la consola de Next.js apuntando a un
`ops-api` desplegado: tiene que empezar por `shared/auth.py`. Es el orden correcto y lo ordena el código
en vez de la buena memoria de alguien.

Queda abierto, y es trabajo de la fase 4: de dónde sale el usuario (`cases.assigned_to` es hoy un
`varchar(80)` sin tabla de usuarios detrás, y eso también hay que decidirlo), cómo se validan los tokens
del Postgres administrado, y qué puede ver cada operador — porque «autenticado» y «autorizado para ver
esta flota» no son lo mismo, y con varios clientes en la misma base la segunda pregunta es la cara.
