# platform

**Qué vive aquí:** los servicios de servidor. `db/` es el esquema de datos y sus migraciones, `shared/` será
el andamiaje común, `ingest_api/` recibirá de los equipos, `ops_api/` servirá a la consola, `worker/` agrupará
eventos en casos y calculará agregados.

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
| `db/modelos.py` | Las catorce tablas. Es la declaración; quien pone la base así es una migración |
| `db/enums.py` | El vocabulario del servidor —estado del caso, código de resolución, acción, tema del outbox—, separado del contrato porque no viaja en ningún evento |
| `db/permisos.py` | Qué puede hacer cada servicio. La política, no su aplicación (ADR 024) |
| `db/comparacion.py` | Cómo se compara el esquema declarado contra el de una base, en un solo lugar |
| `db/dsn.py` | De dónde sale la cadena de conexión. Dos variables, porque son dos privilegios |
| `db/migrar.py` | Correr las migraciones desde Python y no sólo desde la línea de comandos |
| `db/migraciones/versions/` | `0001` el esquema, las particiones, los triggers y la siembra; `0002` los roles y los permisos |
| `postgres.py` | Un Postgres efímero levantado con `initdb`, para pruebas y desarrollo sin Docker |

Las dos decisiones de forma están en el [ADR 023](../docs/adr/023-el-sobre-en-columnas-el-payload-en-jsonb.md)
—sobre en columnas, payload en `jsonb`, columnas generadas para lo que la consola filtra— y en el
[ADR 024](../docs/adr/024-la-base-impone-la-procedencia-no-el-codigo.md) —la consola no puede insertar un
evento, y eso lo impone Postgres y no el código—.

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
