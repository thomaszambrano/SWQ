# ADR 017 — El equipo lleva SoC Qualcomm y la cámara IR en el bus MIPI, no por USB

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

Había que elegir la familia de hardware del equipo de cabina sin comprar todavía (subfase 0.5). Dos cosas
aparecieron al verificar la documentación oficial, y las dos cambian la comparación:

- El soporte de cámaras USB (UVC) de Android está documentado por AOSP para *"lightweight use cases such as
  video chatting and photo kiosks"*, y dice explícitamente que no está diseñado para
  *"performance-intensive, complex tasks involving high-resolution and high-speed streaming"*; la
  configuración de ejemplo topa 1280×720 a 15 fps. Además depende de que el fabricante haya compilado el
  kernel y registrado el proveedor de cámara externa: no es algo que podamos agregar a un equipo ajeno.
- La página de NPU de LiteRT lista Qualcomm, MediaTek, Google Tensor, Intel y Samsung. **Rockchip no está.**
  En un RK3588 la NPU se usa con RKNN, que es otra cadena de herramientas y otro formato de modelo.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Tableta Android robusta más cámara IR por USB | La más barata y la que se consigue ya | El camino UVC de Android no da el ancho de banda ni los fps, y depende del fabricante. Queda descartada por documentación, no por preferencia |
| **SoC Qualcomm con Android y cámara monocroma en MIPI CSI** | Es la única familia cuyo camino de NPU está en la documentación de LiteRT, que es el runtime que ya elegimos | Hoy solo hay kits de desarrollo: sin caja, sin entrada de 9 a 36 V y sin diseño térmico |
| SOM RK3588J industrial de un ODM | Lo más cercano a un producto de cabina: voltaje amplio, rango de −40 a 85 °C, el ODM integra la cámara | Obliga a adoptar RKNN o a renunciar a la NPU y correr sobre la GPU Mali |
| Equipo DMS comercial que deje instalar nuestra app | Robustez IR ya validada | Ningún fabricante publica si lo permite, así que no se puede evaluar desde afuera. Y entrega el veredicto, no la señal cruda (ADR 009) |

## Decisión

El equipo es de la familia Qualcomm con Android, con cámara monocroma de obturador global en el bus MIPI CSI
e iluminador doble de 850 y 940 nm. El motivo es uno: **el runtime de inferencia es lo único de la lista que
no se puede cambiar después sin repetir la fase 2.** Una caja, una fuente de 24 V o un lente se cambian; la
cadena de conversión de modelos y el acelerador atraviesan todo el trabajo de las fases 2 y 3. En el banco
se usa una RUBIK Pi 3 con un módulo OV2311; el equipo de cabina se cotiza a ODM al final de la fase 2, con
una unidad RK3588J cotizada en paralelo para tener el precio de la alternativa sobre la mesa.

## Consecuencia

El equipo se **especifica con la cámara dentro**: ya no es "compramos una tableta y le conectamos algo", y
eso significa cotización a ODM, muestras y plazos, no una compra en línea. La decisión queda **condicionada**
a verificar que la versión de arquitectura Hexagon del QCS6490 esté entre las que publica la página de NPU
(`v65` a `v81`); si no lo está, hay que volver a la comparación. Y queda una obligación nueva que no estaba
en el plan: el iluminador apunta a los ojos de una persona diez horas al día, así que la potencia IR exige
validación de seguridad fotobiológica (IEC 62471) — a 940 nm hace falta más potencia porque el sensor es
menos eficiente, de modo que el ahorro de brillo visible se paga ahí. La comparación completa, con precios y
fuentes, está en [`docs/HARDWARE.md`](../HARDWARE.md).

*Nota del 3 de diciembre de 2026, el mismo día:* la condición se verificó. El QCS6490 es **Hexagon v68**,
que está en la lista de LiteRT, según el mapeo de SoC a arquitectura HTP de ExecuTorch; y el repositorio de
AI Hub de Qualcomm lista el QCS 6490 entre sus plataformas IoT soportadas y LiteRT entre sus runtimes. La
decisión deja de estar condicionada. Lo que queda es confirmarlo por escrito en la cotización del ODM,
porque el número `v68` sale de una cadena de herramientas de terceros y no de una tabla de Qualcomm: las
páginas de Qualcomm se renderizan por JavaScript y no se pudieron leer. Ver `HARDWARE.md` §3.
