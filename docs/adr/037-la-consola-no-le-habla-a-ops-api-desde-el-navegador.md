# ADR 037 — La consola no le habla a `ops-api` desde el navegador

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 31 de diciembre de 2026

## Contexto

El [ADR 034](034-el-operador-es-una-fila-y-la-sesion-un-token-opaco.md) dejó la puerta de la central armada:
el operador es una fila de `operators`, la sesión es un token opaco que dura un turno, y el token viaja en
`authorization`. El [ADR 035](035-el-caso-cambia-de-estado-por-una-funcion-no-por-un-update.md) puso las seis
transiciones detrás de funciones `security definer`, y el
[ADR 036](036-los-indicadores-se-calculan-sobre-el-turno.md) dejó los tres números respondiendo en
`GET /v1/indicadores`. Lo que falta es la pantalla: la fase 4 del `PLAN.md`, que es por donde un operador de
verdad toca todo lo anterior.

Y la pantalla es donde se pierden las garantías de las tres decisiones anteriores, porque el navegador es el
único lugar del sistema que no controlamos. Un token opaco que dura ocho horas deja de valer lo que vale el
día que vive en `localStorage`: cualquier `<script>` de un tercero lo lee, y un token robado es un turno
entero de alguien con permiso sobre casos reales. Lo mismo del otro lado: `ops-api` escucha en la red interna
y su autorización es la columna, no la URL, así que exponerlo al navegador obliga a inventarle un CORS, un
origen permitido y una superficie que hoy no existe.

Hay además una pregunta más chica y más insidiosa: la consola necesita conocer la forma del JSON de
`ops-api` —veinte nombres de campo en inglés, cuatro vocabularios cerrados— y hay dos maneras de conocerla,
generar un cliente desde el OpenAPI o escribirla a mano. La tercera, que es la que pasa de verdad, es
escribirla a mano y que se desincronice.

## Opciones consideradas

**Una SPA que llama a `ops-api` desde el navegador.** Es la forma por omisión y la que deja el token del lado
que no controlamos. Obliga a CORS, a decidir dónde se guarda el token —`localStorage`, que cualquier script
lee, o una cookie que de todas formas tendría que poner un servidor— y a repetir en JavaScript las reglas que
ya son del servidor. Sumaría un segundo origen a una central que entra por una sola URL.

**Next con todas las llamadas del lado del servidor.** El navegador le habla a la consola y la consola le
habla a `ops-api`. El token se guarda en una cookie `httpOnly`, que es exactamente el mecanismo que un script
no puede leer, y `ops-api` sigue sin CORS porque nadie de afuera lo llama. Cuesta un salto de red más por
pantalla, en una red interna y contra un endpoint que ya es rápido.

**Generar el cliente TypeScript desde el OpenAPI.** Elimina la copia a mano y mete un paso de generación en el
camino de cada cambio del servidor: un artefacto generado que hay que acordarse de regenerar es la misma
desincronización, con un archivo más grande y sin nadie que la note.

**Tailwind o una librería de componentes.** Es lo que se usa, y acá sobra: la consola tiene una tabla densa,
un formulario de seis botones y una tabla de indicadores. El valor de un sistema de diseño aparece con muchas
pantallas y muchas manos; con cinco rutas, lo que aparece es la dependencia.

## Decisión

**Ninguna petición a `ops-api` sale del navegador, y la guarda no es una convención sino el empaquetador.**
`console/src/ops/cliente.ts` y `console/src/ops/sesion.ts` empiezan con `import "server-only"`: si un
componente de cliente los importa, la compilación falla. Es la misma forma del resto del sistema —la regla
vive donde no se puede saltar, como el permiso vive en la columna y la transición en la función— aplicada al
único lado donde la regla es un import distraído.

La sesión queda en dos cookies `httpOnly`, `sameSite=lax` y `secure` en producción: `swq_sesion` con el token
opaco y `swq_quien` con el nombre que va en la barra. La vida de la cookie es la del token y no un número
elegido acá, así que la cookie y la sesión del servidor vencen el mismo minuto.

**Los tipos se escriben a mano y la sincronía se prueba.** `console/src/ops/tipos.ts` describe el JSON en
inglés —la URL va en español y el JSON en inglés, y la frontera entre los dos idiomas es ese archivo— y
`platform/tests/test_tipos_de_la_consola.py` lo lee, le saca los nombres de campo y los compara contra
`model_fields` de los modelos de Pydantic, campo por campo y nulo por nulo. La prueba corre en la suite de
Python, que es la que se ejecuta siempre, y no en `console/`, que se ejecuta cuando alguien se acuerda.

**La cola es una URL.** Los filtros son formularios `method="get"`: severidad, vencidos y equipo viajan en la
query, y un filtro deja de ser un estado de la pantalla y pasa a ser una dirección que se pega en un chat. Un
valor que no está en el contrato se ignora en vez de reventar, porque una URL vieja o mal escrita tiene que
dar una cola, no un error. La paginación usa la llave opaca del
[ADR 032](032-la-cola-ordena-por-severidad-y-pagina-por-llave.md) como un parámetro más.

**Una hoja de estilos a mano, y el color reservado.** Sin framework. Lo único con color son las tres
severidades del contrato, `vencido` y `atendido`: en una pantalla que alguien mira ocho horas, el color es la
señal, y cuando todo tiene color no señala nada.

**El tiempo se manda en ISO y se vuelve relativo en el navegador.** «Hace tres minutos» calculado en el
servidor es falso a los cuatro; `Momento.tsx` recibe el instante en ISO y lo pinta cada quince segundos. Es el
único componente de cliente que existe además de los formularios.

**La ventana de los indicadores se elige entre presets, no en un `datetime-local`.** Ese input entrega un
instante sin zona horaria, y un instante sin zona no es un instante: comparado contra el `now` con zona del
servidor no da una ventana rara, da un 500. La consola manda ISO con `Z` calculado en el servidor, y
`ops-api` —que no puede confiar en que su único cliente se porte bien— contesta 422 `ventana-invalida` a
cualquier fecha sin zona.

## Consecuencia

El token no está en ningún lado que un script pueda leer, y `ops-api` no necesita CORS porque sigue sin
tener un cliente en el navegador. La consola es, desde la red, un servicio más que entra por `authorization`,
igual que el worker: si mañana hay una app móvil, entra por la misma puerta del ADR 034 y no hay que mover
nada acá.

El costo es un salto de red por pantalla y que todo lo interactivo pasa por un `server action`: un botón de la
botonera no cambia la pantalla hasta que el servidor contestó. Con seis acciones que escriben en una base eso
es lo que debería pasar de todas formas; con una lista que se actualiza sola no alcanza, y ahí es donde va a
hacer falta el SSE que la fase 4 todavía debe.

La copia a mano de los tipos tiene un dueño: la prueba de Python. La primera vez que corrió encontró que la
consola había inventado dos severidades —`high` y `medium`, que no existen en ningún lado— y que por lo tanto
la mitad de la cola se habría pintado con una clase de CSS inexistente. Eso es exactamente lo que la copia a
mano hace cuando nadie la comprueba, y es la razón de que la comprobación no sea opcional.

Y queda una dependencia que no es técnica: la consola asume que `ops-api` escucha en `127.0.0.1:8001`,
configurable por `SWQ_OPS_API`. Dos servicios que por omisión piden el mismo puerto son una trampa para el día
que alguien los levante en orden distinto, así que el puerto queda escrito en los dos README y no sólo en el
código.
