# ADR 022 — El etiquetador marca lo observado; lo inferido entra por otra puerta

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

El arnés mide un detector contra una anotación. La anotación la escribe una persona mirando un video, y por
eso **la anotación es el techo de todo lo que podamos afirmar**: si la referencia es floja, una tasa de
detección del 95% dice que el detector se parece a quien etiquetó, no que funcione.

La taxonomía del ADR 013 ya separó lo observado de lo inferido del lado del equipo: `prolonged_eye_closure`
lleva una duración medida, `drowsiness_detected` lleva un nivel concluido por el modelo temporal. Del lado de
la referencia esa separación no estaba escrita, y los cuatro tipos de episodio de `harness/referencia.py`
—cierre prolongado, PERCLOS alto, somnolencia, mirada fuera de vía— se podían marcar los cuatro de la misma
manera: alguien ve el video y escribe un tramo.

Eso no se sostiene en tres de los cuatro:

- **Nadie ve un PERCLOS.** PERCLOS es una proporción sobre una ventana. Un etiquetador que escribe «0,31» en
  una ventana de 60 s está estimando, y dos personas estimando dan dos números con una dispersión que nadie
  midió. Es exactamente el puntaje inventado del sistema anterior, con otro nombre.
- **Nadie ve un nivel de somnolencia.** La escala KSS es una **autoevaluación** de catorce puntos: la
  responde quien tiene sueño, no quien lo mira. Un observador externo marcando «moderate» está adivinando el
  estado interno de otra persona a partir de su cara, que es justamente lo que el producto promete *no*
  hacer a ojo.
- **Un microsueño tampoco se ve**, se deriva: lo que se ve es un párpado cerrado, y que ese cierre sea o no
  un episodio depende de un umbral. El ADR 013 ya había sacado `microsleep` de la taxonomía por esto mismo.

Queda un problema práctico encima: etiquetar PERCLOS cuadro por cuadro es caro. Un clip de diez minutos a 30
fps son dieciocho mil cuadros. Si el criterio exige eso para todo el material, no se etiqueta nada.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| El etiquetador marca los cuatro tipos directamente | Un solo formato, trivial de explicar | Tres de los cuatro son conclusiones. La referencia pasa a medir la intuición del etiquetador, y el desacuerdo entre dos personas se vuelve imposible de interpretar: no se sabe si discrepan en lo que vieron o en lo que concluyeron |
| No etiquetar PERCLOS ni somnolencia; sólo cierres y miradas | Honesto y barato | Deja fuera la métrica de referencia del sector y el objetivo de calibración del producto. El reporte perdería dos de sus cinco cifras |
| **Marcar sólo lo observable y derivar el resto por regla** (elegida) | Dos personas comparan lo mismo: tramos vistos. Lo derivado sale igual de las mismas marcas, siempre | Hace falta un formato de marcas y un convertidor, y hay que declarar un umbral y una ventana |
| Etiquetar con un modelo y revisar a mano | Rapidísimo | La referencia quedaría contaminada por el detector que se quiere medir: el modelo se mediría contra su propia opinión corregida |

## Decisión

**El etiquetador marca tramos de lo que vio y nada más:** cierres de párpado, mirada fuera de la vía, tramos
de conducción, y los tramos donde afirma haber marcado *todos* los cierres. De ahí se deriva por regla:

- un **episodio de cierre prolongado** es un cierre que duró más que el umbral declarado en la hoja
  (800 ms por omisión, el límite de microsueño de `ARQUITECTURA.md` §1),
- las **ventanas de PERCLOS** son la fracción de tiempo con el ojo cerrado dentro de cada ventana, calculada
  de los mismos cierres, y sólo dentro de los tramos marcados exhaustivamente,
- la **somnolencia** no se deriva de nada. Entra sólo con una fuente externa declarada —el KSS que el
  conductor se autoevaluó durante la grabación, o la etiqueta que trae el dataset— y el convertidor **se
  niega** a construir un episodio de somnolencia sin esa fuente escrita en la hoja.

**La hoja de marcas es el artefacto que se versiona**, y `anotacion.json` se regenera de ella. Es la misma
forma que la corrida fija del ADR 021, por la misma razón: el umbral y la ventana con los que se derivó
quedan escritos al lado de las marcas, en vez de ser constantes que alguien eligió una vez.

Fuera de un tramo marcado exhaustivamente **no se emite ninguna ventana de PERCLOS**. Un 0,0 donde nadie
miró y un 0,0 donde el conductor tuvo los ojos abiertos se ven iguales en una tabla, y sólo uno de los dos
es un dato. Es el mismo principio que el `monitoring_state_changed` del ADR 013: ausencia de marca no es
ausencia de hecho.

## Consecuencia

El acuerdo entre etiquetadores (`harness/acuerdo.py`) pasa a medir algo interpretable: dos personas que
marcan tramos vistos discrepan en el **instante**, y ése es justo el número que el ADR 019 necesita para
fijar la tolerancia. Si en cambio discreparan en conclusiones, el p95 del desfase mezclaría dos
desacuerdos distintos y no serviría para elegir nada.

El PERCLOS de referencia existe sólo en una parte del material, la que alguien marcó cuadro a cuadro, y los
clips largos van a llegar con `perclos=()`. El reporte ya sabe decirlo. Es preferible a un PERCLOS estimado
en todo el material, que se ve mejor en la tabla y no se puede defender.

La somnolencia de referencia **no va a existir en las grabaciones propias** salvo que se capture el KSS
durante la grabación, lo que convierte una decisión de etiquetado en un requisito del protocolo de
grabación: la planilla de KSS se llena en el carro, no después. En los datasets de terceros entra con la
etiqueta que ellos traen, y la fuente queda escrita clip por clip.

Un cierre marcado por debajo del umbral no se tira: cuenta para el PERCLOS aunque no sea un episodio. Es la
razón de derivar dos cosas distintas de la misma marca en vez de pedir dos etiquetados.

El criterio operativo —qué es un cierre, dónde empieza, qué no se marca— está en `docs/ETIQUETADO.md`. Este
ADR decide qué *puede afirmar* un etiquetador; ese documento dice cómo lo escribe.
