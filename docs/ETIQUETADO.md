# Criterio de etiquetado

Cómo se marca un clip para que sirva de referencia. Escrito el 3 de diciembre de 2026.

Esto no es una guía de estilo: **es la definición de la verdad contra la que se mide el detector.** Una tasa
de detección del 95% contra una referencia floja sólo dice que el detector se parece a quien etiquetó. Todo
lo que está acá existe para que dos personas que no se hablaron marquen el mismo clip de la misma manera, y
para que la diferencia que quede sea una diferencia de ojo humano y no de criterio.

La decisión de fondo está en el [ADR 022](adr/022-el-etiquetador-marca-lo-observado-no-lo-inferido.md):
**el etiquetador marca lo que vio; lo que hay que concluir se deriva por regla o entra por otra puerta.**

---

## 1. Qué se marca y qué no

| Se marca | No se marca |
|---|---|
| Cierres de párpado (los dos ojos) | «Microsueño»: es un cierre más largo que un umbral, y el umbral lo pone la hoja |
| Mirada fuera de la vía | «PERCLOS 0,31»: es una proporción, se calcula de los cierres |
| Tramos con el vehículo en movimiento | Bostezos y cabeceos: son señales que alimentan la inferencia, no episodios (ADR 013) |
| Tramos donde los cierres están marcados **todos** | Un nivel de somnolencia mirando la cara: nadie ve el KSS de otra persona |
| Somnolencia **con una fuente externa declarada** | Nada de lo que hizo el detector: la referencia se escribe sin mirar su salida |

Las cinco marcas y nada más. Si hace falta una sexta, se discute y se agrega acá antes de etiquetar, no
durante: una marca inventada a mitad de un clip es un criterio distinto en la primera mitad y en la segunda.

---

## 2. Las marcas, una por una

### `cierre` — los dos ojos cerrados

**Empieza** en el primer cuadro donde el párpado cubre el 80% o más del iris, en **los dos** ojos.
**Termina** en el primer cuadro donde vuelve a verse el iris descubierto.

- El 80% es el criterio P80, el mismo con el que está definido PERCLOS. Es menos subjetivo de lo que parece:
  entre «un poco entrecerrado» y «el 80% tapado» hay mucha distancia visual.
- **Un ojo solo no se marca.** El contrato admite `eye=left|right`, pero un cierre monocular visto desde una
  cámara es casi siempre un problema de ángulo o de reflejo, no un párpado.
- **Un parpadeo normal también es un cierre.** Dura entre 100 y 150 ms y no va a ser ningún episodio, pero
  cuenta para el PERCLOS. Por eso se marcan todos dentro de los tramos `perclos`.
- **Si el ojo tiembla sin abrirse**, es un cierre solo. El convertidor une dos cierres separados por menos de
  100 ms, porque un ciclo completo de parpadeo no cabe en menos que eso.
- **Si no se puede juzgar** —reflejo en las gafas, cara fuera de cuadro, demasiado oscuro—, no se marca nada.
  Ver §6.

### `mirada` — la mirada fuera de la vía

**Empieza** en el primer cuadro donde la mirada deja la vía; **termina** cuando vuelve. Si la mirada no se ve
pero la cabeza gira lo suficiente como para que la vía quede fuera del campo visual, se marca igual.

- **Los vistazos al espejo y al tablero se marcan.** No se filtran a ojo: un vistazo dura menos de un segundo
  y el umbral de la hoja (2.000 ms por omisión) decide cuáles son episodios. Si el etiquetador filtra, la
  regla de producto se cuela adentro de la referencia y después no hay cómo medir si la regla era buena.
- Mirar al pasajero, al celular o a la guantera es lo mismo que mirar el espejo: un tramo con la mirada
  fuera. El *porqué* no es un dato de la referencia.

### `conduccion` — el vehículo en movimiento

Uno o más tramos. Es el denominador de las falsas alarmas por hora: diez minutos de camión quieto en un
patio bajan la tasa sin que el detector haya mejorado en nada.

- Si el clip es de webcam, en un escritorio, **no se marca conducción**. Entonces el denominador es el clip
  completo y el reporte lo dice.
- Un semáforo de 40 s no se saca: el conductor sigue al volante y el detector sigue teniendo que funcionar.
  Lo que se saca es el vehículo estacionado con el motor apagado o el descanso en un parador.

### `perclos` — dónde los cierres están marcados todos

Un tramo `perclos` es una promesa: «acá adentro no se me pasó ningún cierre». El convertidor sólo emite
ventanas de PERCLOS adentro de estos tramos.

- Hace falta porque etiquetar cierres cuadro a cuadro es caro: diez minutos a 30 fps son dieciocho mil
  cuadros. Lo razonable es marcar exhaustivamente **dos a cuatro minutos por clip**, elegidos antes de
  empezar y no después de ver dónde pasó algo interesante.
- Cada tramo tiene que durar al menos una ventana (60 s por omisión). Lo que sobra al final de un tramo, si
  no completa una ventana, se descarta: un PERCLOS sobre 12 s y uno sobre 60 s no son comparables.
- Fuera de estos tramos **no hay ventanas**, ni siquiera en cero. Un 0,0 donde nadie miró y un 0,0 donde el
  conductor tuvo los ojos abiertos se ven iguales en una tabla y sólo uno de los dos es un dato.

### `somnolencia` — sólo con fuente

Lleva el nivel en la cuarta columna (`mild`, `moderate`, `severe`; `alert` es un conductor despierto y el
contrato no lo admite como detección) y **exige la cabecera `fuente_somnolencia`**. Sin ella, el convertidor
se niega.

Hay exactamente dos fuentes admitidas:

1. **El KSS que el conductor se autoevaluó durante la grabación.** Es una autoevaluación de nueve puntos,
   de «extremadamente alerta» a «luchando contra el sueño»; la responde quien tiene sueño. En la práctica:
   una planilla que se llena en el carro cada diez minutos. Eso convierte esta decisión de etiquetado en un
   requisito del protocolo de grabación, que está en [`GRABACION.md`](GRABACION.md) §5.
2. **La etiqueta que trae el dataset**, citada por su nombre (`UTA-RLDD: clase 2 del sujeto 14`).

El mapeo de KSS a los niveles del contrato está en `enums.py`: 1–3 `alert`, 4–5 `mild`, 6–7 `moderate`,
8–9 `severe`.

---

## 3. La hoja de marcas

Un archivo de texto por **clip y por etiquetador**. Es lo que se versiona: `anotacion.json` se regenera de
acá, igual que la corrida fija se regenera de su libreto.

```
# clip: nocturno-01
# fps: 30
# duracion_ms: 600000
# etiquetador: ana
# umbral_cierre_ms: 800
# umbral_mirada_ms: 2000
# ventana_perclos_s: 60

conduccion	0	540000
perclos	60000	180000
cierre	62140	62290
cierre	71000	72400
mirada	130000	133500
```

- Las cuatro primeras cabeceras son obligatorias. `umbral_cierre_ms`, `umbral_mirada_ms`,
  `ventana_perclos_s` y `fuente_somnolencia` son opcionales y tienen valor por omisión; se escriben igual
  cuando se quiere dejarlo explícito.
- Una marca por línea: `tipo`, `inicio_ms`, `fin_ms`, y el nivel en la cuarta columna si es `somnolencia`.
  Separadas por tabulaciones o por cualquier espacio.
- Las líneas en blanco se ignoran y el orden de las marcas no importa.
- Todo en milisegundos desde el comienzo del clip. Si la herramienta da cuadros:
  `ms = round(cuadro * 1000 / fps)`.
- Los errores salen con el número de línea, porque esto lo escribe una persona.

Y se convierte:

    python -m swq_detector.harness etiquetar marcas/nocturno-01-ana.txt corridas/nocturno-01/anotacion.json

De ahí salen los episodios, el PERCLOS y el denominador. Qué se deriva de qué está en el ADR 022 §Decisión.

### Herramientas

Cualquiera que dé tiempos: ELAN, VIA, CVAT, o el reproductor que sea con la hoja escrita a mano. No hay una
obligatoria; lo que importa es la hoja. Lo que sí hace falta es poder avanzar cuadro a cuadro: para marcar
el comienzo de un cierre con 33 ms de resolución no alcanza con arrastrar una barra.

---

## 4. Doble etiquetado

El punto 5 de la fase 1 pide una parte del material etiquetada dos veces. No es para promediar: es para
**medir cuánto discrepan dos personas**, que es el único argumento honesto para fijar la tolerancia de
emparejamiento del ADR 019 (hoy elegida a ojo).

Reglas:

1. **Independiente de verdad.** Las dos personas marcan el mismo clip sin verse las marcas y sin hablar del
   clip antes. Un «¿este cierre lo contaste?» arruina la medición.
2. **Mismo criterio, misma hoja, mismos umbrales.** Si uno usa 800 ms y el otro 500, lo que se mide es la
   diferencia de umbrales.
3. **Mismos tramos `perclos`**, decididos antes y escritos en los dos lados. Si no, las rejillas no coinciden
   y no hay nada que comparar.
4. Al menos **cinco pares de episodios** entre los dos etiquetados, o la cuenta se niega a sugerir una
   tolerancia. Cinco pares no son una distribución, pero menos tampoco son un número.

Después, dos pasos: cada hoja se convierte en su anotación, y las dos anotaciones se comparan.

    python -m swq_detector.harness etiquetar marcas/nocturno-01-ana.txt  /tmp/ana.json
    python -m swq_detector.harness etiquetar marcas/nocturno-01-beto.txt /tmp/beto.json
    python -m swq_detector.harness acuerdo /tmp/ana.json /tmp/beto.json

Dos marcas cuentan como el mismo hecho si se pisan lo suficiente (IoU temporal ≥ 0,30, a
propósito permisivo: lo que interesa medir es *de cuánto* es el desacuerdo, y un umbral exigente
lo esconde convirtiendo pares discrepantes en marcas sueltas). Qué hacer con lo que sale:

| Lo que sale | Qué significa | Qué se hace |
|---|---|---|
| Solape alto y desfase chico | El criterio es claro | Se usa `tolerancia_sugerida_ms` para el ADR 019 |
| Muchas marcas sueltas de un solo lado | No discrepan en *cuándo*, discrepan en *qué es un episodio* | Se arregla **este documento**, y se vuelve a etiquetar. No se promedia |
| Solape alto y desfase grande | Ven lo mismo y lo ubican distinto | Es exactamente el número que buscábamos |
| Niveles de somnolencia distintos | Dos fuentes distintas, o alguien etiquetó mirando la cara | Se revisa la fuente antes que el etiquetado |

El acuerdo se mide **antes** de medir ningún detector. Una tasa de detección publicada sin saber el acuerdo
de la referencia es una cifra con una incertidumbre que nadie cuantificó.

---

## 5. Casos difíciles, decididos de antemano

| Caso | Regla |
|---|---|
| Gafas con reflejo que tapa el ojo | No se marca cierre ahí. Si pasa en más del 20% del clip, el clip no sirve como referencia (sí sirve para probar robustez) |
| Gafas oscuras | Igual: no se puede juzgar, no se marca |
| La cara sale del cuadro | No se marca nada mientras no se vea. Lo que el detector reporte ahí se lee en la cobertura, no en la tasa |
| De noche, con iluminación IR | Se etiqueta normal si se ve el iris. El clip nocturno es el que más importa y el que peor se etiqueta: marcar con duda es peor que no marcar |
| El conductor se ríe o entrecierra los ojos al sol | No es cierre si no llega al 80%. Entrecerrar sostenido no es un episodio |
| Gira la cabeza y se le ve un solo ojo | No se marca cierre (hace falta ver los dos). Se marca `mirada` si la vía quedó fuera del campo visual |
| Mira el celular en el regazo | `mirada`, como cualquier otra |
| Túnel, contraluz, limpiaparabrisas | Si no se ve, no se marca. La regla es siempre la misma |
| El vehículo está detenido en un semáforo | Sigue siendo conducción |
| Dos cierres pegados con un cuadro de ruido en el medio | El convertidor los une si el hueco es menor a 100 ms. Se marcan tal como se vieron |
| Un cierre que empieza antes del clip | Se marca desde 0. El reporte no sabe qué pasó antes y nosotros tampoco |

**La regla general para todo lo que no esté en la tabla: si hay que dudar, no se marca, y se anota el caso
para agregarlo acá.** Una marca dudosa entra a la referencia con la misma autoridad que una clara, y después
no hay cómo distinguirlas.

---

## 6. Lo que este criterio todavía no resuelve

- **Un tramo no valorable no se declara.** No hay una marca para «acá no se ve». Si el detector emite algo en
  un tramo que el humano no pudo juzgar, eso cuenta como falsa alarma. La atenuación es que ese tramo
  normalmente también es `low_confidence` o `no_face` para el equipo, y entonces aparece en la cobertura, que
  viaja al lado de la tasa (ADR 016). Si el caso resulta frecuente en los clips reales, hay que agregar la
  marca y hacerle sitio en el modelo de referencia.
- **El PERCLOS de referencia va a existir sólo en una parte del material.** Los clips largos llegan con
  `perclos=()` y el reporte lo dice. Es preferible a estimarlo en todo.
- **La somnolencia de las grabaciones propias depende de capturar el KSS en el carro.** Si no se captura, ese
  clip no tiene somnolencia de referencia, y punto.
- **Por debajo de 30 fps no se puede medir la velocidad de apertura del párpado**: a 15 fps un parpadeo son
  dos cuadros. La anotación lo sabe (`permite_velocidad_de_apertura`) y el reporte avisa.

---

## 7. Dónde viven los archivos

```
detector/tests/corridas/<clip>/anotacion.json    la anotación derivada, en el repositorio
marcas/<clip>-<etiquetador>.txt                  la hoja, al lado del clip
```

El **video no entra al repositorio** (`.gitignore` excluye `*.mp4` y `data/`). La hoja y la anotación sí:
pesan kilobytes y son lo que hace falta para rehacer la medición. Un clip sin su hoja es una anotación que
nadie puede volver a derivar.
