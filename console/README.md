# console

**Qué vive aquí:** la consola de despacho en Next.js. La pantalla principal es la cola de casos abiertos.

**Qué no:** el mapa como pantalla de inicio, y jamás datos de mentira. Si una señal no la produce el detector,
no aparece en la interfaz.

```bash
pnpm install            # desde la raíz: es un workspace de pnpm
pnpm --filter @swq/console dev
```

Necesita a `ops-api` levantado. Lo busca en `http://127.0.0.1:8001` salvo que `SWQ_OPS_API` diga otra cosa, y
ese puerto no es el de por omisión a propósito: la ingesta ya ocupa el 8000.

```bash
uv run uvicorn --factory swq_platform.ops_api:crear --port 8001   # en otra terminal, desde platform/
```

## El navegador no conoce a `ops-api`

Es la decisión de la que cuelga todo lo demás ([ADR 037](../docs/adr/037-la-consola-no-le-habla-a-ops-api-desde-el-navegador.md)).
El navegador le habla a la consola, la consola le habla a `ops-api`, y el token opaco del
[ADR 034](../docs/adr/034-el-operador-es-una-fila-y-la-sesion-un-token-opaco.md) vive en una cookie
`httpOnly` que ningún script puede leer. `src/ops/cliente.ts` y `src/ops/sesion.ts` empiezan con
`import "server-only"`: si un componente de cliente los importa, la compilación falla. La guarda es el
empaquetador y no un revisor atento, que es el mismo criterio con el que el permiso vive en la columna y la
transición en una función de Postgres.

De ahí sale lo que la consola **no** hace: no guarda el token en `localStorage`, no necesita CORS en
`ops-api`, y no tiene estado de cliente que sincronizar. Lo único interactivo son formularios que llaman a un
`server action`, y un botón no cambia la pantalla hasta que el servidor contestó.

## Las rutas

| Ruta | Qué hace |
| --- | --- |
| `/entrar` | La puerta. Funciona sin JavaScript. |
| `/casos` | La cola, con los filtros en la URL y paginación por la llave opaca del [ADR 032](../docs/adr/032-la-cola-ordena-por-severidad-y-pagina-por-llave.md). |
| `/casos/[caso]` | El caso: los hechos, la evidencia entera, la auditoría y las seis acciones. |
| `/indicadores` | Los tres números del [ADR 036](../docs/adr/036-los-indicadores-se-calculan-sobre-el-turno.md), por flota, conductor o equipo. |

**Una cola es una URL.** Los filtros son formularios `method="get"`, así que
`/casos?severidad=critical&vencidos=true` se pega en un chat y le abre a otra persona exactamente lo que
estabas mirando. Un valor que no está en el contrato se ignora en vez de reventar: una URL vieja tiene que dar
una cola, no un error.

## Los archivos

| Archivo | Qué resuelve |
| --- | --- |
| `src/ops/tipos.ts` | La forma del JSON de `ops-api`, en inglés y a mano. La frontera entre los dos idiomas. |
| `src/ops/cliente.ts` | Las llamadas. Sólo del servidor, con el token en `authorization` y nunca en la URL. |
| `src/ops/sesion.ts` | Las dos cookies. La vida de la cookie es la del token, no un número elegido acá. |
| `src/ops/errores.ts` | El `problem+json` del servidor traducido a algo que un operador pueda leer. |
| `src/formato.ts` | Duraciones, tiempos relativos y los vocabularios en castellano. `—` donde el servidor dijo `null`. |
| `src/componentes/Momento.tsx` | «Hace tres minutos», calculado en el navegador: en el servidor sería falso a los cuatro. |
| `src/app/globals.css` | Una hoja a mano. Lo único con color son las tres severidades, `vencido` y `atendido`. |

## Las pruebas

```bash
pnpm --filter @swq/console test        # vitest: formato, errores y el cliente con `fetch` falso
pnpm --filter @swq/console typecheck
```

Y la que de verdad importa está del otro lado: `platform/tests/test_tipos_de_la_consola.py` lee
`src/ops/tipos.ts`, le saca los nombres de campo y los compara contra los modelos de Pydantic de `ops-api`,
campo por campo y nulo por nulo. Está en Python porque esa suite se corre siempre; una guarda que vive sólo
acá se ejecuta cuando alguien se acuerda de entrar a esta carpeta. La primera vez que corrió encontró dos
severidades inventadas —`high` y `medium`, que el contrato no tiene— y una clase de CSS que no existía.

## Lo que falta

El refresco en vivo por SSE, el mapa dentro del detalle del caso, y las vistas de tendencia por conductor y
de salud de la flota. La cola de hoy se actualiza cuando alguien recarga.
