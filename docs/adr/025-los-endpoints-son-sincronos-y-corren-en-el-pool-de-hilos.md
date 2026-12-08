# ADR 025 — Los endpoints son síncronos y corren en el pool de hilos, no `async` sobre un driver bloqueante

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 8 de diciembre de 2026

## Contexto

El ADR 003 eligió FastAPI, que es un marco ASGI y cuyos ejemplos están escritos con `async def`. El ADR 004
eligió Postgres, y el acceso a la base en este proyecto es SQLAlchemy 2 síncrono sobre psycopg3: `conexion.execute()`
bloquea el hilo que lo llama hasta que la base contesta.

Esas dos cosas juntas tienen una trampa que no da ningún error. Starlette corre una función declarada con
`def` en un hilo del pool de `anyio` (40 hilos por defecto), y una declarada con `async def` directamente en
el bucle de eventos. Un `async def` que adentro hace una consulta bloqueante no se queja: funciona, y además
funciona bien mientras haya una sola petición a la vez. Lo que pasa es que mientras esa consulta está en
vuelo, **el bucle de eventos está detenido**, y con él todas las demás peticiones del proceso: las de otros
equipos, el `/salud` que mira el orquestador y el `/listo` que mira el balanceador.

El síntoma es el que más cuesta diagnosticar: la latencia sube con la concurrencia, ninguna consulta aparece
lenta en `pg_stat_statements`, el uso de CPU es bajo y las métricas de Postgres están limpias. El tiempo se va
en una cola que no está instrumentada en ningún lado. Y el caso en que aparece es justo el nuestro: la ingesta
recibe lotes de varios equipos a la vez (ADR 010), y un `/listo` que tarda porque otra petición tiene el bucle
tomado hace que el balanceador saque de rotación una réplica que está sana.

La alternativa real —no la teórica— sería `async` de punta a punta: `asyncpg` o psycopg3 en modo asíncrono con
`AsyncSession`. Eso obliga a que todo lo que toque la base sea asíncrono, incluidos los scripts, Alembic y las
pruebas, y a tener cuidado con lo que se puede reusar entre ambos mundos.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| **Endpoints `def`, SQLAlchemy síncrono** | El pool de hilos absorbe el bloqueo y el bucle nunca se detiene; una sola forma de escribir el acceso a datos en servicios, scripts, Alembic y pruebas; el código de consulta se lee igual que en cualquier programa Python | El techo de concurrencia es el pool de hilos (40), no el bucle; cada petición en vuelo ocupa un hilo con su pila |
| Endpoints `async def` con SQLAlchemy síncrono | Se parece a los ejemplos del marco | **Es el error que este ADR existe para evitar**: bloquea el bucle y la falla no se parece a su causa |
| `async` de punta a punta (`asyncpg`/psycopg async) | Techo de concurrencia mucho más alto con menos memoria; es a dónde habría que ir si la ingesta fuera el cuello | Duplica el modo de acceso a datos: Alembic, los scripts de `scripts/` y las pruebas con base real tendrían que volverse asíncronos o mantener una segunda ruta; `await` olvidado en una sesión asíncrona rompe en caliente y no en pruebas |
| Endpoints `async def` que llaman a la base con `run_in_threadpool` | Correcto, no bloquea | Es exactamente lo que hace FastAPI si uno escribe `def`, pero escrito a mano en cada endpoint y fácil de olvidar en uno |

## Decisión

Los endpoints de `ingest-api` y `ops-api` se escriben con `def`. El acceso a la base es SQLAlchemy síncrono, y
dejar que FastAPI mande la función al pool de hilos **es** el mecanismo de concurrencia, no un parche. Un
`async def` se permite solo donde no hay consulta adentro: el `lifespan` de la fábrica y el flujo SSE del
ADR 011, que no es trabajo bloqueante sino una espera.

El pool tiene 40 hilos y el pool de conexiones de `basedatos.py` tiene 5 más 5 de desborde. El segundo número
es el que limita de verdad, y es el que hay que mirar primero cuando la latencia suba.

## Consecuencia

La concurrencia por proceso queda acotada por el pool de hilos y, antes que él, por el de conexiones. Escalar
la ingesta es agregar réplicas, no subir un número en el código; y subir el pool de conexiones sin mirar
`max_connections` de Postgres es cómo se tumba la base desde el servicio. Si algún día un `select` de `ops-api`
necesita cientos de peticiones concurrentes en un proceso, la salida no es mezclar los dos modos en el mismo
servicio: es reabrir este ADR para ese servicio completo.

A cambio queda una sola forma de hablar con la base en todo el repositorio: lo que se escribe en un endpoint
se puede copiar a un script de `scripts/` o a una prueba sin traducirlo, y una consulta lenta aparece lenta en
lugar de aparecer como latencia general.

Lo que se vuelve más difícil de atrapar es la regresión: un `async def` con una consulta adentro pasa las
pruebas y pasa la revisión si nadie se fija. Mientras no haya una guarda automática que lo detecte, la única
defensa es este ADR y el docstring de `platform/swq_platform/shared/app.py`, que lo cita.
