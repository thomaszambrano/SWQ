# Plan de construcción del ML de detección

Documento de plan, complementa `ARQUITECTURA.md` §1 (capa de detección) y §10 (orden de construcción).
Objetivo: definir, paso a paso, cómo se construye la parte de machine learning del motor de detección de
fatiga, en qué orden, con qué datos y cómo se mide cada pieza.

Principio que manda sobre todo el plan (de `ARQUITECTURA.md` §1.1): **las features son el contrato.**
Todo el ML existe para producir features fiables; la decisión final empieza como reglas y migra a un modelo
temporal cuando haya datos propios, sin reescribir el resto.

Regla de oro del orden (de §1.6 y §10): **el arnés de validación se construye ANTES que el detector.**
No se entrena nada que no se pueda medir contra el conjunto de oro.

---

## 0. Qué es "píxel IR" y por qué cambia el plan de datos

La cámara es infrarroja: entrega imagen en escala de grises de la cara iluminada por LED IR (850 o 940 nm),
que funciona de noche y en túnel. Consecuencia para el ML: **casi todo el dato público útil es RGB o de otra
cámara IR distinta a la nuestra.** Un modelo entrenado solo con RGB se degrada al ver nuestro IR. Por eso el
dato IR propio es el activo que hay que construir, y por eso las cabezas de la etapa 2 se entrenan nosotros.

---

## 1. Las tres piezas de ML y su naturaleza

| Pieza | Etapa | ¿Se entrena? | Fuente de datos |
|---|---|---|---|
| Rostro (detección) | 1 | No. Modelo abierto que se usa tal cual | **YuNet**, MIT verificado en los pesos |
| Landmarks del ojo | 1 en banco, 2 en el producto | En banco no; para embarcar, **sí, propio** | MediaPipe en banco (medición, no se distribuye); dato IR propio para lo que se embarca |
| Cabeza de estado de ojo | 2 | **Sí, propio** | MRL Eye (IR) + dato IR propio |
| Cabeza de pose de cabeza | 2 | Se adapta (tipo 6DRepNet) | pesos abiertos + fine-tuning con dato propio |
| Modelo temporal (somnolencia) | 3 | **Sí, propio. Llega al final** | conjunto de oro propio + DROZY (KSS) + UTA-RLDD |

La decisión de la etapa 3 corre como **reglas** hasta que el modelo temporal exista y gane en el arnés.

**Cambio del 3 de diciembre de 2026 (ADR 018).** La fila de landmarks se partió en dos. Google no declara la
licencia de los pesos de MediaPipe Face Landmarker, y un peso sin licencia declarada por quien lo publica no
se embarca. Así que la etapa 1 del producto se queda con la detección de rostro —YuNet, MIT verificado junto
al `.onnx`— y los puntos del ojo pasan a entrenarse con dato propio, como ya pasaba con el estado del ojo.
MediaPipe sigue siendo la referencia del banco: genera etiquetas y línea base, y eso no se distribuye. El
costo es tiempo de la fase 2, y está anotado en `DATASETS.md` §4 y §5.

---

## 2. Orden de construcción del ML

Mapea sobre `ARQUITECTURA.md` §10. Cada fase entrega algo medible antes de pasar a la siguiente.

### Fase 0 — Decidir hardware (bloquea todo lo demás)
- Elegir SoC, cámara IR y longitud de onda (850 vs 940 nm con gafas). §11.
- Comprar dos equipos.
- **Entregable:** equipo real para grabar. Sin esto, cualquier dato recogido no representa al dato de producción.
- **Por qué primero:** el dato de entrenamiento tiene que venir de la MISMA cámara IR que verá en producción.

### Fase 1 — Arnés de validación (ANTES del detector)
- App grabadora en el equipo real: video IR crudo + GPS + marcas de tiempo.
- Criterio de etiquetado escrito (qué es microsueño, qué es cabeceo, qué nivel KSS).
- Reproducción offline en CI: el código del detector corre sobre clips grabados.
- Métricas fijas que se reportan en cada versión (de §1.6):
  - falsas alarmas por hora de conducción (la que mata la adopción),
  - latencia de detección en microsueños,
  - PERCLOS contra referencia,
  - cobertura (% de tiempo con señal confiable),
  - detección en KSS >= 8.
- **Entregable:** un número reproducible. "La versión X tiene Y falsas alarmas/hora sobre el conjunto de oro."

### Fase 2 — Conjunto de oro (el activo más caro y más valioso)
- Grabar con conductores reales, equipo montado donde irá en producción (noche, túnel, gafas, lentes oscuros).
- Etiquetar clips. **Doble etiquetador** en una parte para medir acuerdo entre ellos (kappa).
- Datasets públicos como complemento, verificando licencia comercial:
  - **MRL Eye** (IR, ojo abierto/cerrado) -> entrena la cabeza de estado de ojo.
  - **NTHU-DDD** (IR, gafas/noche, 36 personas) -> el más cercano; requiere solicitud de licencia (empezar ya).
  - **DROZY** (IR cercano + KSS + EEG, 14 sujetos) -> única fuente con etiqueta fisiológica; calibra contra KSS.
  - **UTA-RLDD** (RGB, 60 sujetos, 3 niveles) -> componente temporal, no IR.
  - **DMD** (Vicomtech, multimodal IR) -> investigar; requiere solicitud.
- Partición disciplinada: **split por persona**, nunca por frame (si el mismo conductor está en train y test,
  el número está inflado). Train / validación / test separados por sujeto.
- **Entregable:** conjunto de oro versionado, con criterio de etiquetado y acuerdo inter-etiquetador medido.

### Fase 3 — Línea base determinística (primer detector medible)
- Reglas geométricas sobre features: EAR/MAR + PERCLOS + umbral de microsueño (800 ms-1,5 s).
- Se corre contra el arnés de la Fase 1.
- **Entregable:** el primer número real, antes de entrenar una sola red propia. Es la vara contra la que todo
  modelo posterior tiene que ganar para justificarse.

### Fase 4 — Cabeza de estado de ojo (primer ML propio)
- Clasificador binario abierto/cerrado sobre el recorte del ojo en IR.
- Entrenar con MRL Eye + dato IR propio del conjunto de oro.
- Validar: precisión abierto/cerrado por sujeto no visto, y efecto end-to-end sobre PERCLOS en el arnés.
- **Criterio de aceptación:** mejora PERCLOS contra referencia respecto a la línea base geométrica, con gafas
  y de noche, sin empeorar falsas alarmas/hora.

### Fase 5 — Cabeza de pose de cabeza
- Red tipo 6DRepNet para ángulos grandes (donde la matriz de MediaPipe se degrada).
- Adaptar pesos abiertos + fine-tuning con dato propio etiquetado en pose.
- Validar: error angular y detección de cabeceo (`head_nod`) y mirada fuera de vía (`gaze_off_road`).
- **Criterio de aceptación:** detecta cabeceo real que la geometría pierde, sin inflar falsos positivos.

### Fase 6 — Modelo temporal de somnolencia (el ML central, al final)
- GRU o TCN sobre ventana de 30-60 s de features (PERCLOS, duración de parpadeo, pose, velocidad, horas al volante).
- Entrenar con conjunto de oro + UTA-RLDD (temporal) + DROZY (anclaje a KSS).
- Objetivo de calibración: detección en **KSS >= 8** (umbral DDAW).
- Se compara contra las reglas de la Fase 3 en el MISMO arnés.
- **Interruptor:** solo se enciende en producción si gana a las reglas en falsas alarmas/hora y latencia de
  microsueño. Si no gana, se queda apagado y el sistema sigue con reglas. Nunca bloquea la operación.
- **Entregable:** modelo temporal versionado, con su número contra el conjunto de oro.

### Fase 7 — Iteración continua
- Cada evento de producción viaja con `detector_version` y `thresholds_version` (ver `ARQUITECTURA.md` §6, §8).
- Los clips nuevos (sobre todo falsos positivos reportados) alimentan el conjunto de oro.
- Umbrales remotos y versionados: se sube sensibilidad en un piloto sin recompilar, con trazabilidad.
- Cada versión nueva se mide offline contra todo el histórico antes de desplegarse por etapas con rollback.

---

## 3. Features: el contrato entre el ML y la decisión

Lo que las etapas 1-2 producen y la etapa 3 consume (reglas o modelo, da igual):

| Feature | Origen | Regla inicial (Fase 3) | Evento |
|---|---|---|---|
| PERCLOS (ventana 30-60 s) | cabeza de ojo | > umbral sostenido | `perclos_high` |
| Cierre continuo del ojo | cabeza de ojo | 800 ms - 1,5 s | `microsleep` |
| Duración / velocidad de apertura de parpadeo | cabeza de ojo | parpadeo lento | contribuye |
| Pose de cabeza | cabeza de pose | cabeceo vs. vía | `head_nod` |
| Mirada | cabeza de pose | fuera de vía sostenido | `gaze_off_road` |
| Ausencia de rostro + movimiento | etapa 1 + GPS | sin rostro > N s | `no_face` |
| Varianza imagen / histograma IR | señal de cámara | imagen tapada | `camera_blocked` |
| Velocidad, horas al volante | GPS/OBD + turno | modulan severidad | — |

---

## 4. Riesgos del plan y cómo se controlan

| Riesgo | Control |
|---|---|
| Hardware no decidido bloquea el dato | Fase 0 es prerrequisito duro; no se graba dato "provisional" con otra cámara |
| Pocos datos IR propios | Se opera con reglas (Fase 3) mientras se acumula; el ML no es prerrequisito para lanzar |
| DROZY tiene solo 14 sujetos para KSS | KSS es objetivo de calibración, no único juez; el juez primario es el conjunto de oro propio |
| Licencias NTHU-DDD y DMD con trámite lento | Iniciar solicitud en Fase 2, en paralelo; no son ruta crítica si el dato propio avanza |
| Número inflado por fuga de datos | Split por persona obligatorio; test con sujetos nunca vistos |
| Papers reportan 97-98% no comparables | El único número válido es el del conjunto de oro propio; no se citan cifras de papers como meta |

---

## 5. Definición de "funciona"

El ML de detección se considera listo para un piloto cuando, medido en el arnés sobre el conjunto de oro:

1. La línea base de reglas (Fase 3) tiene una tasa de falsas alarmas/hora tolerable para conductores reales.
2. Las cabezas IR (Fases 4-5) mejoran PERCLOS y cabeceo con gafas y de noche sin empeorar las falsas alarmas.
3. El modelo temporal (Fase 6), si se enciende, gana a las reglas en falsas alarmas/hora y latencia de microsueño.
4. Todo evento es trazable a la versión de detector y de umbrales que lo produjo.
