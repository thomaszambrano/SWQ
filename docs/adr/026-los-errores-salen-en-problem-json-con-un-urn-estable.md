# ADR 026 — Los errores salen en `problem+json` con un URN estable, y nunca reflejan la entrada

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 8 de diciembre de 2026

## Contexto

El que lee los errores de `ingest-api` no es una persona: es un Android en una cabina (ADR 002) que tiene que
decidir sin intervención entre tres cosas que se parecen en la pantalla y no se parecen en nada en el código.

1. **Reintentar más tarde.** La base no contesta, el servicio está arriba pero no listo, hay rate limit.
   El lote se queda en el outbox y se vuelve a mandar.
2. **Descartar el lote.** El cuerpo está mal armado o el firmware manda un tipo con datos inválidos.
   Reintentarlo es mandar el mismo error mil veces.
3. **Dejar de hablar.** La credencial fue revocada (ADR 005). Seguir intentando es un equipo robado
   golpeando la puerta.

Confundir la primera con la segunda es cómo un equipo se queda con el outbox lleno descartando telemetría
buena (ADR 020) por un lote que nunca va a entrar. Confundir la segunda con la tercera es cómo un equipo
legítimo se desconecta solo.

Con un cuerpo del estilo `{"error": "credencial inválida"}` esa decisión se toma comparando cadenas de texto,
y el día que alguien corrija una tilde o cambie «inválida» por «no válida», el firmware de todas las cabinas
cambia de comportamiento sin que nadie haya tocado el firmware. El código HTTP solo no alcanza: 403 puede ser
«esta credencial no alcanza» o «esta credencial fue revocada», y la respuesta correcta a cada uno es distinta.

Hay un segundo problema, y es de datos. Un error de validación de Pydantic trae en cada entrada un campo
`input` con el valor que falló. Devolverlo es eco: lo que entró vuelve a salir. En este sistema lo que puede
venir en un cuerpo de ingesta incluye el `driver_ref` y el `shift_id`, y el que manda un lote no es
necesariamente el que va a leer el error —hay un proxy, un log del equipo y un operador en medio—. La
excepción inesperada tiene la misma forma del problema: el texto de un error de SQLAlchemy trae el SQL y a
veces los valores de los parámetros.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| **`application/problem+json` (RFC 9457) con `type: urn:swq:error:<slug>`** | Formato estándar, ya documentado; el `type` es un identificador estable y comparable, separado del texto humano; admite campos propios (`request_id`, `maximo_bytes`) sin romper a quien no los conoce | Un estándar más que aprender; obliga a mantener la tabla de slugs y a no renombrarlos nunca |
| `{"detail": ...}`, el default de FastAPI | Cero trabajo | El contenido es texto libre, distinto según qué capa falló, y no hay nada estable que comparar |
| Código propio en el cuerpo (`{"code": "E042", ...}`) | Estable y comparable, igual que el URN | Hay que inventar y documentar el formato entero; un `E042` no se puede leer sin la tabla al lado, y la tabla se desactualiza |
| `type` como URL (`https://swq.../errors/credencial-revocada`) | Es lo que recomienda el RFC, y puede servir una página | Promete documentación que nadie va a escribir: la promesa se convierte en un 404 dentro de un mensaje de error. El URN identifica sin prometer |

## Decisión

Todos los errores de los servicios de servidor salen con `content-type: application/problem+json` y el cuerpo
de la RFC 9457: `type`, `title`, `status`, `detail` opcional y los campos propios que haga falta. El `type` es
un URN con prefijo `urn:swq:error:` y es la parte estable del contrato: el equipo compara `type`, nunca `title`
ni `detail`, que son redacción para humanos y pueden cambiar sin aviso.

Dos reglas más, que el formato no da gratis:

- **El `request_id` va en todos los cuerpos de error**, incluido el 500. Es el único campo que sirve igual en
  los dos lados: el equipo lo guarda en su log y con él se encuentra en el servidor la línea completa que no
  se publicó.
- **La entrada del cliente no se refleja.** De un error de validación salen `loc`, `type` y `msg` —dónde falló
  y por qué—, nunca `input` ni `ctx`. De una excepción inesperada en producción sale el `status` y el
  `request_id`, y nada más; el detalle queda en el registro.

Los cuatro manejadores (`ErrorDeServicio`, `HTTPException`, `RequestValidationError`, `Exception`) convierten a
esta forma, así que un 404 de Starlette y un 503 nuestro se leen igual del otro lado.

## Consecuencia

Un slug publicado es contrato: renombrar `urn:swq:error:no-existe` rompe firmware instalado igual que cambiar
una columna rompe una consulta. Agregar slugs es libre; renombrarlos no, y la tabla de `errores.py` es tan
pública como el contrato de eventos del ADR 006.

Depurar desde el lado del equipo se vuelve más incómodo a propósito: el 500 no dice qué pasó, y el único
camino es pedir la línea del servidor con el `request_id`. Eso obliga a que el registro sirva —si el
`request_id` no está en la línea de error, no hay forma de cerrar el círculo—, y es la razón por la que la
guarda que lo acuña es la más externa de la pila y la red de errores va por dentro de ella.

El tope de cuerpo se implementa a mano (`TopeDeCuerpo`) en vez de usar el `max_body_size` que trae FastAPI,
porque el nativo responde `text/plain` cuando el `content-length` viene declarado y `{"detail": ...}` cuando el
cuerpo llega en trozos: dos formas distintas, ninguna de ellas `problem+json`. Un equipo tendría que saber
parsear tres formatos según cómo mandó el lote.
