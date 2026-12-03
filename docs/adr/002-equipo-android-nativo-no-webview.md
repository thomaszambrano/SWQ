# ADR 002 — Equipo Android nativo en Kotlin, no WebView

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

La detección tiene que correr con la pantalla apagada, durante un turno entero, en un equipo fijo en cabina.
El detector anterior vivía dentro de una WebView, y `requestAnimationFrame` se pausa cuando la pantalla se
apaga: eso solo es un detector mientras alguien lo esté mirando. También hay que llegar a la NPU del equipo y
a CameraX, que es donde se gana o se pierde la latencia.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| WebView con Capacitor | Reusa el código de la consola, un solo lenguaje | Se pausa con la pantalla apagada. No hay acceso al acelerador. Es la falla que estamos corrigiendo |
| Flutter | Una base para Android y iOS | iOS no está en el plan, y la cámara y la inferencia terminan en código nativo igual |
| **Kotlin nativo con CameraX y servicio en primer plano** | El servicio es dueño del ciclo de vida, no la UI. Acceso directo a cámara, GPU y NPU | Nada se comparte con la consola. Hay que mantener un tercer lenguaje |

## Decisión

El equipo es una app Android nativa en Kotlin: CameraX con `ImageAnalysis`, servicio en primer plano con
`WakeLock` parcial y exclusión de optimización de batería, y la UI como vista opcional del servicio. El
runtime de inferencia es LiteRT con delegado de GPU, y la NPU del SoC cuando esté elegido. Nada se construye
sobre NNAPI, que está deprecado y empieza a removerse en 2027.

## Consecuencia

Hay tres lenguajes en el producto, así que el contrato de eventos tiene que generarse para los tres y
compilarse en los tres (ADR 006). El presupuesto de latencia —menos de 200 ms del cuadro al pito— y el
throttling térmico pasan a ser números medidos y reportados como salud del equipo, no notas al pie. Y la
elección del SoC deja de ser un detalle de compra: define el delegado de inferencia.
