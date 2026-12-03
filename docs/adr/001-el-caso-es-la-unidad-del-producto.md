# ADR 001 — El caso, no la alerta, es la unidad del producto

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

El producto anterior era un detector con una pantalla. Sonaba un pito, la pantalla cambiaba de color y nada
más ocurría: no quedaba un hecho con dueño, nadie tenía que responder por él y al día siguiente no había
forma de decir qué pasó. La consola mostraba un mapa en vivo, que es decoración y no trabajo.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Flujo de alertas con tablero | Lo más barato de construir. Es lo que ya existía | No deja rastro, no se audita y nadie responde. Ya se probó que no es un producto |
| **Casos: eventos agrupados, con estado y dueño** | Hay qué cerrar, quién lo cerró y con qué motivo. Se puede auditar y se puede vender | Exige transacciones, máquina de estados, SLA y una consola de verdad |
| Alertas más reportes manuales | Rápido de mostrar | El reporte lo escribe una persona a mano: se deja de llenar en la segunda semana |

## Decisión

La unidad del producto es el **caso**: uno o más eventos agrupados, con severidad, SLA que corre, dueño y un
cierre con motivo. El evento es el hecho inmutable; el caso es el trabajo. La pantalla principal de la consola
es la cola de casos abiertos, y el mapa aparece dentro del caso como contexto de dónde pasó.

## Consecuencia

La base de datos tiene que soportar una máquina de estados con transacciones y restricciones, lo que fija
Postgres (ADR 004). Una detección que no abre un caso no existe para el producto, así que el detector no se
mide por lo que ve sino por los casos que produce. El indicador del MVP se cuenta en casos, no en alertas
(ADR 016). Y aparece trabajo que antes no existía: definir quién atiende, en cuánto tiempo y qué significa
cerrar bien.
