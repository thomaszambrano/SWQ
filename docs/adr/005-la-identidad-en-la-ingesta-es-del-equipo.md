# ADR 005 — La identidad en la ingesta es del equipo, no del usuario

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

El sistema anterior escribía a la base con la llave pública (`anon key`) de Supabase. Con esa llave, que
viaja en cualquier cliente, se podía escribir la posición de cualquier camión de la flota. Fue el hueco más
grave que tenía y no vuelve en ninguna forma. Hay que decidir quién es el sujeto autenticado en la ingesta:
la persona que maneja o el equipo fijo en cabina.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Llave pública compartida | Nada que provisionar | Cualquiera escribe por cualquiera. Es el hueco que estamos cerrando |
| Credencial por usuario | La identidad es de quien maneja | El conductor cambia de vehículo y de turno; un equipo sin sesión abierta deja de reportar, y lo que deja de reportar es la evidencia |
| **Credencial por equipo** | El equipo es fijo, se provisiona una vez y se puede revocar si lo roban | Hay que construir provisioning: un paso de instalación con su procedimiento |

## Decisión

Cada equipo recibe una credencial propia en la instalación, guardada en el Keystore de Android con respaldo
de hardware. De ahí se emite un token de vida corta; la credencial de larga vida nunca viaja en cada request.
Quién maneja es un atributo del turno, no la llave de autenticación. mTLS con certificado por equipo queda
en la hoja de ruta y se vuelve rentable si entra el broker MQTT (ADR 010).

## Consecuencia

Un equipo robado se revoca sin tocar a los demás, y un evento siempre tiene un emisor verificable aunque
nadie haya marcado turno. Aparece un procedimiento de instalación que hay que escribir y sostener, porque un
equipo mal provisionado no reporta. La atribución a una persona se resuelve por el turno, que es otra
decisión (ADR 014).
