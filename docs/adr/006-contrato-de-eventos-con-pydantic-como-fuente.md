# ADR 006 — El contrato de eventos tiene a Pydantic como fuente única

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

Tres lenguajes tienen que coincidir en qué es un evento: Kotlin en el equipo que lo arma, Python en el
servidor que lo recibe y TypeScript en la consola que lo muestra. En el sistema anterior el desfase entre
esas tres ideas era lo que hacía desaparecer en silencio los eventos de fatiga: nadie rechazaba nada, el
campo simplemente no llegaba.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Escribirlo tres veces a mano | Cero herramientas | El desfase es cuestión de semanas, y es silencioso |
| Protobuf o OpenAPI como fuente | Generadores maduros para los tres lenguajes | Una fuente más que mantener junto a los modelos del servidor, que van a existir igual |
| **Pydantic como fuente, JSON Schema publicado, tipos generados** | El servidor valida con lo mismo que define. Un solo lugar que cambiar | El generador de tipos es nuestro, y un generador propio puede emitir algo mal |

## Decisión

Los modelos de Pydantic son la fuente. De ahí sale el JSON Schema versionado, que es lo que consume quien no
es nosotros, y de ahí un generador propio en Python emite los tipos de TypeScript y de Kotlin. El corpus de
ejemplos se escribe **a mano**: generado solo probaría el generador, y a mano los archivos *son* la
especificación. La defensa contra un generador con bugs es que lo generado tiene que compilar y pasar el
corpus en los tres lenguajes, y CI regenera y falla si el árbol cambia.

## Consecuencia

Agregar un tipo de evento rompe la compilación en Kotlin y en TypeScript hasta que alguien decida qué hace
el equipo y qué hace la consola con él, y rompe una prueba hasta que tenga su ejemplo de oro. Lo que no se
reparte igual es la validación: de las 21 reglas del contrato, Pydantic atrapa 21, el JSON Schema 11 y
kotlinx.serialization 3, porque JSON Schema no puede comparar dos campos entre sí. El servidor es la puerta,
y de ahí sale una obligación para la fase 5: **el equipo no puede saber que armó un evento inválido**, así
que un 422 no puede contar como entregado ni borrar el evento de la cola.
