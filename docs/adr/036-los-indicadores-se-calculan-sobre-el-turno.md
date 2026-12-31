# ADR 036 — Los indicadores se calculan sobre el turno

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 27 de diciembre de 2026

## Contexto

El `PLAN.md` cierra la fase 3 con tres números: **incidentes por cada 1.000 km monitoreados, tiempo de
respuesta y tasa de confirmación.** Son los que deciden si todo lo anterior midió algo —el
[ADR 016](016-incidentes-por-mil-kilometros-monitoreados.md) ya había fijado que la métrica del detector no es
«alertas por día» sino una tasa sobre kilómetros monitoreados— y son los que va a mirar alguien que no escribió
nada de esto.

La base ya tiene todo lo que hace falta y no hay migración en esta decisión: `shifts` tiene `started_at`,
`trips` trae `distance_km` y `monitored_distance_km` con el `trip_end`, `events` tiene familia y turno, y
`cases` tiene `opened_at`, `acknowledged_at`, `state` y `resolution_code`. La consola ya tiene `select` sobre
las siete tablas. Lo que falta no son datos sino **decidir sobre qué población se divide**, que es donde un
indicador se vuelve mentira sin que nadie se dé cuenta: numerador y denominador salen de tablas distintas, con
marcas de tiempo distintas, y basta con elegir mal el corte para que la cifra no corresponda a nada.

El caso que obliga a decidir es el turno nocturno. Uno que arranca a las 23:00 del lunes y termina a las 07:00
del martes tiene sus eventos repartidos entre dos días y sus viajes también, y cada tabla los reparte distinto:
los eventos por `occurred_at`, los viajes por cuándo se cerró cada uno. Preguntar «¿cuántos incidentes por
1.000 km hubo el lunes?» sobre esas dos poblaciones devuelve un número que no es de nadie.

## Opciones consideradas

- **Contar por `occurred_at` y dividir por los kilómetros del mismo rango de fechas.** Es lo directo, y es el
  error: la ventana corta el numerador por una columna y el denominador por otra. En un turno nocturno los
  eventos de la madrugada caen del otro lado del corte que los kilómetros del viaje que los produjo, y la razón
  compara dos poblaciones que no se corresponden. Además, `events` no tiene índice por `occurred_at` —tiene
  `ix_events_shift_occurred`, que empieza por el turno—, así que el camino equivocado también es el lento.
- **Precalcular los agregados en una tabla diaria con el barrido del
  [ADR 031](031-el-barrido-del-reloj-no-pasa-por-el-outbox.md).** Es lo que hay que hacer cuando la flota sea
  grande, pero hoy congela las decisiones de agrupamiento antes de saber cuáles importan: el que mira la
  pantalla todavía no sabe si quiere cortar por conductor, por equipo o por vehículo, y una tabla diaria obliga
  a elegir hoy. Se puede agregar después sin romper el contrato, porque la URL no cambia.
- **Tres consultas, una por indicador.** Cada una se lee mejor por separado y cada una podría llegar con una
  ventana distinta: tres endpoints que se consultan en tres momentos devuelven tres poblaciones. La exposición y
  la atención tienen que salir del mismo conjunto de turnos o la tasa de confirmación habla de unos casos y la
  tasa por kilómetro de otros.
- **El turno como unidad, una sola consulta, agregada después por la llave que se pida.** Es la decisión.

## Decisión

`GET /v1/indicadores` con `desde`, `hasta`, `agrupar` (`flota`, `conductor`, `equipo`), `equipo` y `conductor`.
Una sola consulta, y cuatro decisiones dentro:

1. **La unidad es el turno.** La ventana elige turnos por `started_at` y un turno cuenta **entero** en la
   ventana en la que empezó. De ese mismo conjunto salen los kilómetros, los eventos y los casos, así que
   numerador y denominador son siempre de la misma población. De paso la consulta anda por donde hay índice:
   `shifts.started_at` para elegir y `ix_events_shift_occurred` para contar.
2. **La tasa no viaja sin su cobertura, y vale `null` cuando no hay con qué dividir.** `per_1000km` sale al
   lado de `coverage` —monitoreado sobre recorrido—, porque una tasa baja puede significar que no pasó nada o
   que el equipo estaba ciego. Y cuando no hubo kilómetros monitoreados la respuesta es `null`, no `0`: un cero
   se lee como «no pasó nada» cuando lo que pasó es que no se midió. La regla vive en una función, `_razon`, y
   no en cada indicador. Los kilómetros sólo cuentan viajes **cerrados**: `monitored_distance_km` llega con el
   `trip_end`, y contar el viaje en curso como un viaje de cero kilómetros bajaría la cobertura de la flota a
   mitad de turno cada vez que alguien mira la pantalla.
3. **El tiempo de respuesta se mide hasta el acuse, sólo sobre los casos que tuvieron uno, y en percentiles.**
   Un promedio sobre diez casos de un minuto y uno de catorce horas dice setenta y seis minutos, que no le pasó
   a nadie; van `p50_s` y `p90_s`. Los que nadie acusó no son un cero rapidísimo ni se excluyen en silencio: los
   que el barrido del ADR 031 cerró sin que nadie los tocara se cuentan en `unattended`, que es donde duelen.
4. **La tasa de confirmación se calcula sólo sobre los veredictos**, `confirmed_true` contra `false_alarm`. Un
   caso vencido, uno duplicado o uno donde el conductor no contestó no son opiniones sobre el detector, y
   meterlos en el denominador contesta otra pregunta. Los cinco códigos que no son veredicto salen igual, cada
   uno contado aparte, porque explican el tamaño de la muestra: una tasa del 100% sobre dos casos de cuarenta no
   es una tasa.

Sólo son incidentes las familias `drowsiness` y `distraction`. Las otras cuatro del contrato —observabilidad,
interacción, operación y salud— le pasan al equipo, no al conductor, y sumarlas al numerador haría que **tapar
la cámara subiera la cifra**, que es exactamente lo que el ADR 016 vino a cerrar.

Dos detalles de forma. Los turnos cuyo `driver_id` no resolvió contra ningún conductor se agrupan bajo la llave
`sin-conductor` y se muestran: es un problema de datos maestros, y esconderlo dentro del total de la flota es
perder justo el dato que dice que hay que arreglarlo. Y la ventana sale en la respuesta además de en la URL,
porque los dos extremos tienen valor por omisión —siete días hacia atrás— y un número por 1.000 km sin saber de
qué semana es no es un número. El tope es un año y un día, que no es un límite de la base sino de la pantalla:
pedir cinco años de turnos en una petición sincrónica es un `timeout` disfrazado de reporte.

## Consecuencia

Los tres números del `PLAN.md` existen y se pueden pedir cortados por flota, por conductor o por equipo, sin
tocar el esquema y sin permisos nuevos. El turno como unidad hace que ninguna de las tres cifras se pueda
calcular sobre una población distinta de las otras dos, y eso deja de depender de que quien escriba la próxima
consulta se acuerde: están en la misma.

Lo que se paga es precisión del corte. Un turno cuenta entero en el día en que empezó, así que «el martes» es
«los turnos que empezaron el martes» y no «las horas del martes», y para un informe por hora del día esta
consulta no sirve. Es el precio correcto mientras la pregunta sea «¿cómo viene la flota esta semana?», y si
algún día hace falta la otra, hace falta la tabla diaria precalculada, no cambiar este corte.

Lo que queda abierto es el volumen. Cada petición recorre los turnos de la ventana y sus eventos, y eso escala
con los días por la cantidad de equipos. Con la flota del piloto es inmediato; con cien equipos y un año de
ventana no lo va a ser, y ahí entra la tabla diaria —detrás de la misma URL, porque el contrato no cambia—.

Y hay un `null` que es parte del contrato y no un hueco: `per_1000km`, `coverage`, `rate`, `p50_s` y `p90_s`
valen `null` cuando no hay denominador. La consola los tiene que saber mostrar como «todavía no» y no como
cero, que es lo que la primera pantalla va a querer hacer.
