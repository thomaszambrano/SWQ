# ADR 012 — El MVP se construye con un simulador de equipo, sin esperar hardware

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

No hay cámara IR, ni equipo elegido, ni cabina donde instalarlo. La elección del hardware depende de pruebas
que todavía no se pueden hacer —cómo responde 940 nm con gafas, sobre todo— y la compra ocurre al final de
la fase 2. Mientras tanto, el servidor, la consola, la cola de casos y el arnés no dependen de la cámara.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Esperar el hardware | Todo se prueba contra lo real desde el principio | Semanas o meses de nada, y la decisión de compra queda sin información que podríamos tener |
| Construir solo con webcam | Hay imagen real | Prueba el detector, no el sistema. Y ninguna cifra de webcam vale como resultado en IR |
| **Simulador de equipo que habla el contrato** | Todo el lado servidor se termina y se mide antes de comprar | Un simulador amable prueba solo el camino feliz, y da una falsa sensación de terminado |

## Decisión

Hay un paquete `simulator` en el monorepo que emite el mismo contrato de eventos que emitirá el equipo, por
el mismo transporte. El servidor, el worker, la consola y la cola de casos se construyen y se miden contra
él. El detector se desarrolla en paralelo con video, y el hardware se elige sobre papel en la subfase 0.5.

## Consecuencia

El simulador tiene que ser **hostil** o no sirve: relojes desviados, eventos duplicados, lotes fuera de
orden, cortes de red a mitad de envío, outbox lleno, tipos de evento desconocidos. Esa es la parte que hay
que sostener con disciplina, porque la tentación es que pase siempre. Y una regla que se mantiene: ningún
número producido por el simulador se presenta como resultado de detección; prueba el sistema, no el detector.
