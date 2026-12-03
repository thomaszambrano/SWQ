# ADR 013 — Taxonomía v1: 17 tipos en 6 familias, y tres contratos separados

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

Había que fijar qué tipos de evento existen antes de escribir el contrato. La tentación era un solo tipo
genérico con campos libres, que es lo que hace cualquier sistema apurado, o un solo contrato para todo lo
que se mueve: la señal que produce el detector, el evento que viaja al servidor y el caso que alguien cierra.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Un evento genérico con campos libres | Nunca hay que cambiar el contrato | Nadie puede validar nada, y en seis meses hay cuatro formas distintas del mismo evento. La consola termina adivinando |
| Un solo contrato para señales, eventos y casos | Un solo modelo que aprender | Duplica la máquina de estados del caso en dos lugares, y el equipo tendría que poder afirmar cosas que no puede saber |
| **Tres contratos separados y 17 tipos cerrados** | Cada contrato tiene las garantías que necesita. Un tipo nuevo es una decisión visible | Tres modelos, y agregar un tipo cuesta trabajo a propósito |

## Decisión

Tres contratos con garantías distintas: **señales** (telemetría, se puede perder), **eventos** (del equipo al
servidor, al menos una vez, idempotentes) y **casos** (del servidor y la consola, transaccionales). Los
eventos son 17 tipos en 6 familias, cerrados. El ejemplo que sostiene la separación: **el equipo no puede
emitir `device_offline`** —si está desconectado no manda nada—, así que ese hecho solo lo puede afirmar el
servidor. Tres consecuencias de la misma regla: no hay tipo `microsleep`, porque una cámara observa cierre de
párpado y no un microsueño; la observabilidad es **una sola transición** y no un evento por estado; y bostezo
y cabeceo son **señales**, no eventos, porque tres eventos para el mismo instante inflan el conteo sin
agregar información (ADR 009).

## Consecuencia

Agregar un tipo rompe la compilación en Kotlin y en TypeScript y rompe una prueba hasta que tenga su ejemplo
de oro (ADR 006). El sobre lleva `family` además de `kind`, para que un servidor viejo pueda clasificar y
contar lo que no entiende: un evento con tipo desconocido se guarda crudo e íntegro, nunca se descarta,
porque la evidencia de un siniestro no se puede perder por una diferencia de versión. Con un borde afilado:
un tipo desconocido con el sobre roto **sí** se rechaza, porque si no bastaría inventar un `kind` para que
cualquier basura entrara a la base sin validar.
