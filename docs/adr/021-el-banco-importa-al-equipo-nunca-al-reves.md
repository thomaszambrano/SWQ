# ADR 021 — El banco importa al equipo simulado, y el equipo no sabe que lo están midiendo

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

El arnés del ADR 008 sabía medir y no tenía con qué. Sus pruebas armaban eventos a mano en una fábrica del
banco: sin outbox, sin secuencia, sin entrega y sin servidor. Eso alcanza para probar que una tasa divide
bien, y no alcanza para probar nada de lo que de verdad se rompe en producción, que es el camino del dato.

El simulador del ADR 012 produce exactamente ese camino —outbox acotado, red que falla, servidor que
deduplica— y las dos piezas existían sin tocarse. Conectarlas obliga a decidir quién importa a quién, y la
decisión no es de estilo: el arnés se va a usar para comparar versiones del detector, y lo que vale de una
comparación es que el medido no pueda acomodarse a la medida.

Hay además un hecho que ninguna de las dos piezas resolvía sola: **el arnés no puede verificarse a sí
mismo.** Si el reporte dice 87,5% de detección, nada dentro del arnés dice si ésa es la cifra correcta.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| El simulador importa al arnés y emite desde una anotación | El clip queda del lado del que lo "vive" | El equipo conocería la anotación y la métrica con la que lo miden: la tentación de emitir exactamente lo que el emparejador cuenta queda a un `import` de distancia, y en el equipo real esa dependencia no existe |
| Un tercer paquete que importa a los dos | Ninguno de los dos se contamina | Un paquete más por una función; y el día que el detector real entre, el puente tiene que vivir donde vive el banco |
| **El banco importa al simulador** (elegida) | La dependencia va en la dirección en que ya va el mundo: quien mide conoce al medido, no al revés | `swq-detector` depende de `swq-simulator` en el `pyproject`, que a primera vista parece al revés |
| Un stream grabado y fijo en el repositorio, sin tocar | Cero dependencias nuevas | Un archivo que nadie puede regenerar al cambiar el contrato; y seguiría sin existir la respuesta conocida |

## Decisión

El puente vive en `swq_detector.harness.libreto` y la dependencia va en un solo sentido: el banco importa
`swq_simulator`; el equipo simulado no sabe que existe un arnés, ni qué es una anotación, ni qué es una tasa
de detección. El equipo recibe órdenes —emití esto, cambiá a este estado, pasá tanto tiempo— y nada más.

El stream se escribe **al revés, desde el resultado.** Una `Fidelidad` declara por construcción qué va a
pasar: este episodio no se detecta, este otro llega 400 ms tarde, acá hay una falsa alarma, acá la cámara
está tapada un minuto. Todo por índice y por milisegundo, nunca por probabilidad. El reporte tiene entonces
una respuesta conocida de antemano, y una métrica que no coincide con el libreto es un bug del arnés.

Lo que se mide es lo que **llegó al servidor**, no lo que el equipo quiso mandar. Cuando el outbox descarta
(ADR 020), la diferencia aparece como un hueco en `seq`, y el arnés se niega a medir un stream con huecos.

## Consecuencia

`swq-detector` carga con `swq-simulator` como dependencia, y eso obliga a que el simulador se quede siendo
lo que dice ser: si alguna vez se le mete un atajo —emitir sabiendo qué se espera de él— el arnés deja de
verificar nada y nadie se entera, porque las pruebas seguirían en verde. Queda escrito acá para que esa
revisión tenga dónde apoyarse.

El libreto se vuelve responsable de rechazar lo que no puede cumplir: una falsa alarma puesta dentro de un
episodio del mismo tipo el arnés la contaría como duplicado, así que el libreto la rechaza antes de tocar
nada, en vez de prometer una cifra que el reporte nunca va a mostrar. Cada promesa nueva de `Fidelidad`
trae consigo la obligación de decidir cuándo es imposible.

Y la respuesta conocida es tan buena como el libreto: esto verifica el arnés y el camino del dato, no la
calidad de un detector —que todavía no existe— ni el realismo del clip. La `Corrida` sale con
`Procedencia.SIMULADOR` y el reporte abre diciéndolo (ADR 012).
