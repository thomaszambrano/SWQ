# ADR 019 — La regla de emparejamiento es la métrica: uno a uno y tres resultados

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

El ADR 008 decidió construir el arnés de validación antes que el detector. Al escribirlo apareció la
pregunta que el ADR 008 no responde: cuando el etiquetador marcó un episodio de 10,0 s a 11,0 s y el
equipo emitió eventos en 10,2 s, 10,4 s y 10,8 s, ¿cuántas detecciones hubo?

No es una pregunta de detalle. Casi toda la capacidad de hacer que un detector se vea mejor de lo que es
está en esa respuesta, no en el detector:

- Si los tres eventos cuentan como tres aciertos, **cualquier** detector sube su tasa de detección
  emitiendo más seguido. La histéresis —repetir la alerta mientras la condición persiste, que es un
  comportamiento deseable para el conductor— se convierte en una mejora de métrica gratis.
- Si los dos eventos extra cuentan como falsas alarmas, el mismo detector hunde su FA/h por hacer algo
  razonable, y el incentivo se invierte: conviene alertar una vez y callarse.
- Si el emparejamiento no es uno a uno, un solo evento bien ubicado entre dos episodios cercanos "detecta"
  los dos, y la tasa de detección deja de medir episodios.

Hay una segunda pregunta, del mismo tipo: un evento que llega 400 ms **antes** del inicio etiquetado.
Puede ser un detector que anticipa, o un etiquetado corrido. Las dos cosas importan y las dos se ven en el
signo.

Y una tercera: con el episodio etiquetado de 10,0 s a 11,0 s, ¿cuánto se puede desviar un evento y seguir
siendo el mismo hecho? El etiquetado humano del instante exacto en que un párpado quedó cerrado tiene un
error del orden del segundo, así que la tolerancia no puede ser cero; pero una tolerancia grande hace que
eventos de otro momento emparejen.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Contar cada evento dentro del episodio como un acierto | Es lo que sale de un `for` ingenuo sobre los eventos | Premia la histéresis: la tasa de detección sube sin detectar nada nuevo |
| Contar el primero como acierto y los demás como falsas alarmas | Castiga el ruido | Castiga también el comportamiento correcto, y mezcla dos hechos distintos en el mismo número |
| **Uno a uno, el episodio más temprano primero, con tres resultados: verdadero, duplicado, falso** | Ni la histéresis sube la detección ni hunde las falsas alarmas; el ruido queda visible en su propia columna | Hay que explicar tres números en vez de dos |
| Emparejamiento óptimo (Hungarian) en vez de codicioso | Maximiza los emparejamientos en casos ambiguos | Con tolerancia de 1,5 s los casos ambiguos son raros, y un algoritmo que nadie puede reproducir a mano vuelve el número inauditable |
| Latencia en valor absoluto | Un solo número, más fácil de leer | Esconde la anticipación y el etiquetado corrido, que son las dos cosas que el signo distingue |

## Decisión

El emparejamiento es **uno a uno** entre episodios etiquetados y eventos del tipo correspondiente, en orden
de inicio del episodio, codicioso: cada episodio toma el primer evento disponible de su tipo que caiga en
`[inicio − tolerancia, fin + tolerancia]`, y ese evento queda consumido.

De ahí salen cuatro cuentas, no dos:

1. **verdadero** — el episodio y su evento;
2. **perdido** — el episodio sin ningún evento disponible;
3. **duplicado** — un evento del tipo correcto, dentro de la ventana de algún episodio, que llegó cuando ese
   episodio ya estaba emparejado. **No es un acierto y no es una falsa alarma:** es histéresis, y va en su
   propia columna del reporte porque el conductor sí la escucha;
4. **falso** — un evento que no cae en la ventana de ningún episodio de su tipo. Acertar el instante no es
   acertar el hecho: un `gaze_off_road` dentro de un episodio de cierre de párpado es falso.

La **latencia conserva el signo**: `offset del evento − inicio etiquetado`. Los percentiles son de rango más
cercano, sin interpolar, porque interpolar con cinco episodios inventa valores que ningún episodio tuvo.

La **tolerancia** es un parámetro de la corrida, con 1.500 ms por omisión, y **viaja en el reporte**: una
tasa de detección sin su tolerancia no se puede comparar con otra.

El **tipo tiene que coincidir** además del instante. El puente entre los tipos de episodio de la referencia
y los `kind` del contrato es una sola tabla (`KIND_ESPERADO`), con una prueba de totalidad: si el contrato
renombra un `kind`, falla la prueba, en vez de volver ese episodio inemparejable para siempre y reportarlo
como pérdida del detector.

## Consecuencia

El reporte tiene una columna que casi ningún artículo de DMS publica —duplicados— y eso es a propósito: es
la que permite leer la tasa de detección sin preguntarse cuánto de ella es repetición.

Un detector no puede mejorar su número con la frecuencia de emisión. Puede mejorarlo detectando antes
(latencia), detectando más episodios (tasa) o emitiendo menos fuera de episodio (FA/h), que son las tres
cosas que queremos que mejore.

Las tres cifras del emparejamiento no son comparables entre corridas con distinta tolerancia, así que la
tolerancia va en el reporte y en el JSON, no sólo en el código.

Queda una decisión abierta que este ADR no cierra: **cuál es la tolerancia correcta.** 1.500 ms es un valor
elegido por el orden de magnitud del error de etiquetado humano, no medido. Cuando haya clips doblemente
etiquetados (etapa 1, punto 5 del plan) se va a poder medir la dispersión entre etiquetadores y fijar la
tolerancia en ese número, que es el único argumento honesto para elegirla. La cuenta ya está escrita
—`harness/acuerdo.py`, `comparar_anotaciones(...).tolerancia_sugerida_ms`, el p95 del desfase de inicio
entre dos etiquetados del mismo clip— y se niega a dar un número con menos de cinco pares. Hasta que haya
clips para alimentarla, el reporte dice cuál tolerancia se usó y **avisa** cuando es la de por omisión, para
que nadie lea la tasa de detección sin saber que cuelga de una constante elegida a ojo.

Lo que sí se puede medir hoy es **cuánto importa la constante**, que es una pregunta distinta de cuál
es la correcta: `harness/sensibilidad.py` vuelve a emparejar el mismo stream a varias tolerancias y
reporta cuánto se mueve la tasa de detección entre vecinas. Si no se mueve, la deuda es contable y la
cifra publicada es del detector; si salta, la cifra es en buena parte de la constante y no se debería
citar sin el barrido al lado. Esto no cierra la decisión abierta —sigue haciendo falta el etiquetado
doble— pero la vuelve una deuda medida en vez de una deuda declarada.

Este ADR sólo describe el emparejamiento. Que una tasa no viaje sin su cobertura es el ADR 016, y que
ningún número de simulador cuente como resultado de detección es el ADR 012; las tres reglas viven en el
mismo módulo y se prueban juntas.
