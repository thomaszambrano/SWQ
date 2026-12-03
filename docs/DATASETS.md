# Datasets y pesos preentrenados

Qué son, qué permite su licencia, y qué se puede usar para entrenar lo que se vende.

Licencias verificadas leyendo la fuente oficial el **3 de diciembre de 2026**. Donde una licencia se
contradice consigo misma, queda anotada como contradictoria en vez de resuelta hacia el lado cómodo.

---

## 1. Para qué los queremos

Son la materia prima del **arnés de validación** de la fase 1: video de conductores con etiquetas de
referencia, que es lo único que permite responder "¿funciona?" con un número en vez de con una opinión.

El proyecto anterior eligió sus umbrales con alguien haciendo caras frente a la cámara. Así se llega a
alertar a los 3 o 4 segundos y a confundir un parpadeo con un microsueño.

---

## 2. Qué es cada uno

| Dataset | Modalidad | Sujetos | Volumen | Acceso |
|---|---|---|---|---|
| **NTHU-DDD** | IR activo, 640×480 AVI | 36 | ~9,5 h | Acuerdo de licencia por correo |
| **DMD** (Vicomtech) | RGB + profundidad + IR | ~37 | Grande | Formulario + cuenta Box + términos |
| **DROZY** (ULg) | NIR + EEG/EOG/ECG/EMG, con KSS | 14 | Pequeño | Descarga en ORBi con licencia |
| **UTA-RLDD** | RGB | 60 | ~30 h | Descarga directa |
| **UL-DD** (dic 2025) | Video 3D + IR + postura + HR/EDA/SpO₂, con KSS | 19 | 24,5 TB | Zenodo restringido, correo institucional |
| **YawDD** | RGB, cámara bajo el espejo | — | 322 + 29 videos | Login IEEE DataPort, 4,94 GB |
| **CEW** | RGB, recortes de ojo 24×24 | 2.423 | ~20 MB | Descarga directa |
| **MRL Eye** | IR, recortes de ojo | — | ~85k imágenes | **No localizable hoy** |

### NTHU-DDD — el más parecido a nuestro caso

Universidad Nacional Tsing Hua. **Iluminación infrarroja activa**, que es obligatoria porque un camión
rueda de noche. Incluye sujetos con gafas y con gafas de sol, que es el modo de falla número uno de
cualquier detector de ojos. Conducción simulada, escenarios de día y de noche, anotación por cuadro.

El conjunto completo son 36 sujetos; la página oficial indica que el de entrenamiento trae 18.

Existe un espejo en Kaggle llamado **NTHUDDD2**. No lo usamos: no se puede verificar que sea el mismo
dato ni bajo qué términos se redistribuye, y usar una copia de licencia desconocida es peor que no
tener el dato.

### DMD — el más rico en anotación

Driver Monitoring Dataset, de Vicomtech (España). Multimodal, con anotación temporal detallada:
acciones del conductor, manos en el volante, oclusiones de cámara, si está hablando, objetos en escena.

Las anotaciones vienen en **OpenLABEL** (estándar ASAM), lo cual tiene un valor aparte del dato: es un
formato de verdad, no un CSV inventado por un laboratorio, y nos sirve de referencia para cómo etiquetar
nuestro propio conjunto de oro. Publican dos herramientas abiertas: **TaTo** para anotar y **DEx** para
explorar.

### DROZY — el que define el umbral regulatorio

Privación de sueño controlada de 28 a 30 horas, con polisomnografía y autoevaluación en la **escala
KSS** (Karolinska Sleepiness Scale). Importa porque la regulación europea de somnolencia define el aviso
en **KSS ≥ 8**, y DROZY es donde esa escala está correlacionada con señales fisiológicas.

**Advertencia:** el release público **ya no incluye las imágenes NIR crudas**, retiradas por espacio. Lo
que queda valioso son las etiquetas KSS con polisomnografía.

### UTA-RLDD — somnolencia real, no actuada

60 participantes, 3 videos cada uno (alerta, vigilancia baja, somnoliento), ~30 h de RGB grabado por los
propios sujetos con su celular o webcam. 51 hombres y 9 mujeres, de 20 a 59 años.

El dato más útil de este dataset no es su tamaño: **observadores humanos clasificando esos videos
acertaron menos del 60%.** Esa es la medida real de dificultad de la detección temprana, y es el contexto
que falta cuando un paper reporta 97–98%.

### UL-DD — el más completo, y el más cerrado

Universidad de Louisiana en Lafayette, publicado en diciembre de 2025. 19 sujetos, sesiones continuas de
40 minutos en estado alerta y somnoliento, con KSS autoevaluado cada cuatro minutos. Video 3D facial,
video infrarrojo, postura, ritmo cardíaco, actividad electrodérmica, oximetría, temperatura de piel,
acelerómetro y sensor de agarre del volante.

Es el dataset técnicamente más cercano a lo que querríamos, y el de acceso más restringido: 24,5 TB,
Zenodo restringido, exige cuenta registrada y **correo institucional o corporativo de I+D** — rechaza
proveedores de correo personal.

### MRL Eye — no localizable

Estaba en este documento como descarga directa útil desde el primer día. **Esa afirmación no se pudo
verificar:** la URL del dataset devuelve hoy la página general del laboratorio, sin dataset, sin licencia
y sin enlace de descarga. Queda como pendiente de rastrear, no como recurso disponible.

---

## 3. El veredicto de licencias

Esta es la sección que manda sobre todas las demás. **Ninguna de las fuentes públicas que revisé está
limpia para entrenar los pesos de un producto comercial.**

| Fuente | Lo que dice la licencia | Comercial | Procedencia |
|---|---|---|---|
| **DROZY** | Investigación y evaluación; prohíbe desarrollo de producto comercial | **No** | Clara |
| **CEW** | *"provided for research purposes to a researcher only and not for any commercial use"*, y prohíbe redistribuir | **No** | Clara |
| **RT-BENE / RT-GENE** | CC BY-NC-SA 4.0; *"commercial usage is not permitted"* | **No** | Clara |
| **UL-DD** | Campo: CC BY 4.0. Acuerdo de uso: *"scientific research and no other"*. Se contradice | **No** sin aclaración escrita | Clara |
| **DMD** | "Academic and scientific use" | Por confirmar | Clara |
| **NTHU-DDD** | Acuerdo de licencia por firmar | Por confirmar | Clara |
| **YawDD** | Campo: CC BY 4.0. Instrucciones: *"You can use all videos for research"*. Se contradice | Dudoso | Clara |
| **Open Images V7** | Anotaciones CC BY 4.0 (Google); imágenes CC BY 2.0, con aviso de Google: *"we make no representations or warranties regarding the license status of each image"* | Parcial | Por imagen |
| **Roboflow Universe** | Plan público: *"you will only use the Services for your own internal, non-commercial use"* | **No** | **Turbia** |
| **Kaggle (espejos de DDD, NTHUDDD2)** | "Unknown" o derivada de UTA-RLDD sin heredar términos | **No** | **Turbia** |
| **MRL Eye** | Ninguna licencia localizable | Sin verificar | Sin verificar |

### Las dos cubetas, y por qué la segunda es la peligrosa

**Procedencia clara, licencia restrictiva.** DROZY, CEW, RT-BENE, UL-DD. Se sabe quién hizo el dato y
dice explícitamente que no. Molesto, pero honesto y fácil de respetar.

**Etiqueta permisiva, procedencia turbia.** Roboflow, los espejos de Kaggle, repositorios de GitHub que
declaran CC BY 4.0 sobre imágenes alojadas en Baidu Netdisk y publicadas por alguien que no figura como
autor del paper. Esta cubeta *parece* resuelta, y no lo está:

> **Un CC BY 4.0 otorgado por quien no es dueño de las imágenes no otorga nada.**

Lo verificado en los términos de Roboflow, que es el caso más documentado:

- El plan público limita el uso a *"your own internal, non-commercial use"*.
- CC BY 4.0 no es una revisión de nada: es **el valor por defecto** cuando quien sube no especifica
  licencia (*"If you do not specify a license, then you agree that… such User Content shall be licensed
  pursuant to the Creative Commons CC BY4.0 License"*).
- Quien sube garantiza tener los derechos, pero **esa garantía corre hacia Roboflow, no hacia quien
  descarga**, y Roboflow no verifica nada ni representa nada sobre la procedencia.
- Y en sus propios términos, *"use by Roboflow to provide the Services pursuant to these terms is a
  'noncommercial' use"*.

Es el mismo problema del espejo NTHUDDD2 que ya habíamos descartado, pero con una etiqueta de licencia
encima que lo disimula. Para un producto que procesa **rostros de personas identificables**, esto no es
una formalidad: es dato biométrico sin cadena de consentimiento.

---

## 4. Los pesos preentrenados: el mismo problema, otra capa

El hallazgo que cambia el plan: **no necesitamos un dataset grande de somnolencia.** La etapa que
necesita millones de imágenes —detectar la cara y los landmarks— no la entrenamos nosotros, viene de un
modelo preentrenado. Así que la pregunta de licencia se muda de los datos a los pesos.

Y ahí está la trampa que hay que revisar en cada modelo del proyecto:

| Modelo | Licencia del **código** | Licencia de los **pesos** | ¿Se puede embarcar? |
|---|---|---|---|
| **YuNet** (OpenCV Zoo) | MIT | MIT — *"All files in this directory are licensed under MIT License"* | **Sí** |
| **InsightFace** (RetinaFace, SCRFD) | MIT — *"no limitation for both academic and commercial usage"* | *"available for non-commercial research purposes only"* | **No** |
| **MediaPipe Face Landmarker** | Apache-2.0 (el repositorio de código) | **No declarada por Google.** Sólo un espejo de terceros en Hugging Face dice `apache-2.0` | **No** — ADR 018 |
| **PINTO model zoo** | MIT en la raíz | Por modelo; el de RetinaFace trae un MIT **encima de pesos que arriba son no comerciales** | No fiable |

**InsightFace es el caso de referencia para todo el proyecto:** código MIT con la frase explícita de que
no hay limitación comercial, y pesos restringidos a investigación no comercial, en el mismo repositorio.
Su política cubre también los pesos que la biblioteca de Python descarga sola. Mirar el badge de licencia
del repositorio y seguir adelante es exactamente cómo se mete un problema legal en producción — y es la
biblioteca que casi cualquier tutorial de detección facial usa por defecto.

**Regla que queda fija:** antes de usar cualquier peso preentrenado, se verifica la licencia **de los
pesos**, no la del repositorio, y se anota aquí con la cita literal. Un modelo convertido (ONNX, TFLite)
no mejora la licencia de lo que convirtió.

### La procedencia de YuNet, verificada el 3 de diciembre de 2026

Se verificó bajando los archivos directamente, no leyendo la página del repositorio. Cuatro licencias
distintas conviven en la cadena, y la que manda es la que está pegada a los pesos:

| Dónde | Qué dice | Por qué importa |
|---|---|---|
| `opencv_zoo/models/face_detection_yunet/LICENSE` | **MIT License, Copyright (c) 2020 Shiqi Yu** | Está en el **mismo directorio que el `.onnx`**. Es la verificación que exige el ADR 015, y da el veredicto |
| `opencv_zoo/LICENSE` (raíz) | Apache License 2.0 | Es la del repositorio. Mirar sólo esto es el error que el ADR 015 prohíbe, incluso cuando el resultado es benigno |
| `ShiqiYu/libfacedetection.train/LICENSE` (origen del entrenamiento) | **BSD 3-Clause, Copyright (c) 2022-2026 Shiqi Yu** | Obliga a conservar la atribución y prohíbe usar el nombre del autor para promocionar. Es una obligación nuestra si embarcamos el modelo |
| WIDER Face (el dato de entrenamiento) | *"License: Creative Common License (cc by-nc-nd)"* | **No comercial y sin derivadas.** Es la tensión que resuelve el ADR 018 |

El README del modelo fija el origen exacto, con *commit*, lo cual permite auditarlo:
*"Model source: https://github.com/ShiqiYu/libfacedetection.train/blob/a61a428929148171b488f024b5d6774f93cdbc13/tasks/task1/onnx/yunet.onnx"*.
El peso por defecto hoy es `face_detection_yunet_2026may.onnx`, de forma de entrada dinámica y pensado para
OpenCV 5.x; quedan publicadas la variante `2023mar` de forma fija y una cuantizada `int8bq`. **Para el banco
conviene la de forma fija:** una entrada dinámica es flexibilidad que no necesitamos y una fuente de
diferencias entre lo que mide el arnés y lo que corre en el equipo.

### Lo que MediaPipe no dice

La página oficial de Google del Face Landmarker describe el *bundle* —*"The following models are packaged
together into a downloadable model bundle"*— y **no declara licencia ni términos de uso** de
`face_landmarker.task`. La columna "Model Cards" de su tabla enlaza a un repositorio de **Hugging Face de la
comunidad** (`litert-community/MediaPipe-FaceLandmarker`), que declara `apache-2.0` y lo atribuye a los PDF
de tarjeta de modelo de Google, y que además afirma que el `.task` es idéntico byte a byte al artefacto que
Google publica. Eso último es procedencia, no licencia: un tercero no otorga licencia sobre un archivo
ajeno. Dos cosas útiles que sí dice esa tarjeta, por si alguna vez se usa en banco: declara fuera de alcance
*"any form of surveillance or identity recognition"*, y **no publica el dato de entrenamiento** —sólo los
conjuntos de evaluación—, de modo que ni siquiera se puede repetir con MediaPipe el análisis que se le hizo
a YuNet.

Conclusión en el ADR 018: fuera del producto, admisible como herramienta de medición.

---

## 5. Qué sale de todo esto

La arquitectura de tres etapas absorbe el problema mejor de lo que estaba previsto:

| Etapa | Cuánto dato necesita | De dónde sale |
|---|---|---|
| **1. Cara** | Millones de imágenes | **Pesos preentrenados de licencia permisiva verificada.** YuNet (MIT, verificado en los pesos) es el candidato; InsightFace queda descartado y MediaPipe queda fuera del producto por el ADR 018. No entrenamos nada acá |
| **2. Landmarks, cabezas especializadas** (estado de ojo, pose) | Miles de recortes | **Nuestra propia grabación.** Y de todas formas tenía que venir de la cámara IR definitiva |
| **3. Modelo temporal** | Secuencias de features | Nuestro por construcción: se entrena sobre features, no sobre píxeles |

**Ese corrimiento de los landmarks cuesta trabajo y hay que decirlo.** La tabla original daba por hecho
que la etapa 1 entregaba cara *y* landmarks desde pesos preentrenados, y el único modelo con buena malla
—MediaPipe— no tiene licencia declarada por quien lo publica. Así que la etapa 1 queda reducida a detectar
la cara, y los puntos del ojo pasan a la etapa 2, con nuestro dato. La fase 2 se alarga; el arnés del ADR
008 no cambia, porque mide features, no de dónde salieron. La alternativa era embarcar un peso sin licencia,
y esa no es una alternativa.

"Las features son el contrato" era un argumento de modularidad. También es lo que **confina el problema
de licencias a la etapa 1**, que es justo donde un modelo permisivo lo resuelve. La etapa 2 necesita poco
dato, y ese poco lo grabamos nosotros con consentimiento.

Y los datasets académicos no se caen del plan. Cambia su papel:

> Los datasets públicos sirven para **medir y comparar**: construir el arnés, fijar la línea base, saber
> si una versión es mejor que la anterior. **No** para entrenar los pesos que se venden.
>
> Lo que se vende se entrena con **nuestro propio conjunto de oro**, grabado con la cámara IR
> definitiva, con consentimiento, y tratado como dato biométrico bajo la Ley 1581.

Esa separación ya estaba en el plan por una razón técnica — el dato de entrenamiento tiene que venir de
la misma cámara que verá en producción — y ahora está verificada como restricción legal de **todas** las
fuentes revisadas, no de algunas. Las dos razones apuntan al mismo lado.

**Incluso el uso para medir hay que verificarlo.** Si una licencia prohíbe el benchmarking con fines
comerciales, es mejor saberlo antes de construir el arnés encima.

### La vía pagada, que es una opción real

Existen vendedores que licencian datasets de monitoreo de conductor **con derechos comerciales
explícitos**, incluidos conjuntos sintéticos que simulan entornos DMS. Cuesta dinero y resuelve el
problema de raíz: cadena de consentimiento documentada y licencia que permite entrenar. No la descarto;
queda como gestión para pedir cotización cuando haya presupuesto, y como alternativa si el conjunto de
oro propio resulta más lento de grabar de lo previsto.

---

## 6. Lo que no puedo hacer yo

Tres cosas, y ninguna es un detalle de permisos:

1. **No puedo enviar correo.** No hay herramienta de correo en esta sesión.
2. **No puedo firmar un acuerdo de licencia.** Es un compromiso legal y lo firma una persona.
3. **No puedo declarar una afiliación.** Decir "soy de la universidad X" sin serlo es una
   tergiversación en un trámite legal, y además quedaría escrito con tu nombre.

Lo que sigue está listo para enviar. Faltan sólo los datos marcados con «...».

---

## 7. Solicitud a NTHU-DDD

**Pasos:** llenar el *Dataset License Agreement* de la página oficial, firmarlo, y enviarlo adjunto.

- **Para:** `cvlablai636@my.nthu.edu.tw`
- **Asunto:** `Dataset on Driver Drowsiness Detection from Video`

Borrador del cuerpo, en inglés:

```
Dear NTHU Computer Vision Lab,

I am writing to request access to the Driver Drowsiness Detection (DDD) dataset.

Requester:    «nombre legal completo»
Affiliation:  «afiliación»
Role:         «cargo»
Country:      Colombia
Email:        «correo»

Purpose of use. We are developing a driver monitoring system for commercial
vehicle fleets in Colombia. We intend to use the dataset for evaluation and
benchmarking only: to build a validation harness that measures false alarms per
hour, microsleep detection latency, and PERCLOS agreement against reference
annotations, and to compare successive versions of our own detector.

We do not intend to train shipped model weights on this data, and we do not
intend to redistribute it. Models deployed in production will be trained on our
own recordings, captured with the final IR camera and with recorded consent.

Because our setting is commercial rather than purely academic, I would like to
ask explicitly whether the license permits this use. If it does not, I would
appreciate knowing whether a separate arrangement is possible. We would rather
ask first than assume.

The signed Dataset License Agreement is attached.

Thank you for making this dataset available.

«nombre»
«cargo», «organización»
```

El párrafo que pregunta por el uso comercial es deliberado. Preguntar puede costar un "no"; no preguntar
y que se descubra después cuesta el proyecto.

---

## 8. Solicitud a DMD (Vicomtech)

**Pasos oficiales:** formulario de descarga en `dmd.vicomtech.org` → crear cuenta de Box si no se tiene
→ aceptar términos y condiciones → llega la carpeta de video por correo.

Datos a tener a mano antes de abrir el formulario:

| Campo típico | Qué poner |
|---|---|
| Nombre y apellidos | «nombre legal completo» |
| Correo | «correo» — uno que se revise, la carpeta llega ahí |
| Organización | «organización» |
| País | Colombia |
| Propósito | Evaluation and benchmarking of a driver monitoring system for commercial fleets. Building a validation harness to measure false alarms per hour, detection latency and PERCLOS agreement. No redistribution. Production weights trained on our own IR recordings. |

Al aceptar los términos, **guardar el texto** en `data/licencias/` (fuera del repositorio) y anotar acá
la fecha y qué permite exactamente.

Vale la pena bajar también **TaTo** y **DEx** de su GitHub, aunque no se use el dataset: son referencia
directa de cómo anotar en OpenLABEL, que es lo que vamos a necesitar para nuestro conjunto de oro.

---

## 9. Dónde vive el dato

Fuera del repositorio — `data/` está en `.gitignore`.

```
data/
  nthu-ddd/
  dmd/
  uta-rldd/
  licencias/     ← acuerdos firmados y términos aceptados, nunca en git
```

**UTA-RLDD:** `sites.google.com/view/utarldd/home`. Son ~30 h de video; conviene bajarlo cuando haya
arnés que lo consuma, no antes, y verificar sus términos antes de medir con él.

---

## 10. Registro de solicitudes

Se llena a medida que se envían. Sin fecha anotada, el criterio de salida de 0.6 no se cumple.

| Dataset | Enviada | Estado | Licencia permite | Notas |
|---|---|---|---|---|
| NTHU-DDD | — | Borrador listo | Por confirmar | Pregunta explícita por uso comercial |
| DMD | — | Borrador listo | Por confirmar | "Academic and scientific use" |
| DROZY | — | Descartada para entrenar | **No comercial** | Sirve por las etiquetas KSS. Sin NIR crudo |
| UTA-RLDD | — | Descarga directa | Por verificar | Bajar cuando haya arnés |
| UL-DD | — | No solicitada | Contradictoria | Exige correo institucional. 24,5 TB |
| YawDD | — | No solicitada | Contradictoria | Login IEEE + aviso de suscripción |
| CEW | — | Descartada | **No comercial** | Prohíbe redistribuir |
| MRL Eye | — | No localizable | Sin verificar | Rastrear si todavía existe |

---

## 11. Pendientes de verificar

No bloquean la fase 0. Bloquean la fase 2, cuando haya que elegir pesos de verdad.

- [x] Licencia real de los pesos de **MediaPipe Face Landmarker**. *Verificado el 3 de diciembre de 2026:*
      Google no la declara; la declaración viene de un espejo de la comunidad. Queda fuera del producto
      (ADR 018, §4).
- [x] Procedencia de **YuNet**: con qué dato se entrenó y bajo qué términos. *Verificado el 3 de diciembre
      de 2026:* MIT junto a los pesos, origen fijado por *commit*, repositorio de entrenamiento BSD-3, y
      WIDER Face CC BY-NC-ND como riesgo residual asumido (ADR 018, §4).
- [ ] Si **MRL Eye** sigue publicado en algún lado con licencia verificable.
- [ ] Cotización de al menos un vendedor comercial de datasets DMS, para tener el precio de la vía limpia.

---

## Fuentes

- [NTHU-DDD, página oficial](http://cv.cs.nthu.edu.tw/php/callforpaper/datasets/DDD/)
- [DMD, sitio oficial](https://dmd.vicomtech.org/) · [proceso de descarga](https://www.vicomtech.org/en/news/detail/562_vicomtech-develops-the-driver-monitoring-dataset-dmd-an-opensource-driver-monitoring-system-now-available-for-academic-and-scientific-use) · [paper](https://arxiv.org/html/2008.12085v1)
- [DROZY](https://www.drozy.ulg.ac.be/) · [acuerdo de licencia](https://orbi.uliege.be/bitstream/2268/191620/5/DROZY-LicenseAgreement-20180718.pdf)
- [UTA-RLDD](https://sites.google.com/view/utarldd/home) · [paper](https://arxiv.org/pdf/1904.07312)
- [UL-DD en Zenodo](https://zenodo.org/records/17978727) · [paper](https://arxiv.org/pdf/2507.13403)
- [YawDD en IEEE DataPort](https://ieee-dataport.org/open-access/yawdd-yawning-detection-dataset)
- [CEW, página oficial](https://parnec.nuaa.edu.cn/_upload/tpl/02/db/731/template731/pages/xtan/ClosedEyeDatabases.html)
- [RT-GENE / RT-BENE](https://github.com/Tobias-Fischer/rt_gene)
- [Open Images V7, datos y licencias](https://storage.googleapis.com/openimages/web/factsfigures_v7.html)
- [Términos de Roboflow](https://roboflow.com/terms)
- [YuNet en OpenCV Zoo](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) ·
  [licencia MIT junto a los pesos](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE) ·
  [`libfacedetection.train`, BSD-3](https://github.com/ShiqiYu/libfacedetection.train/blob/master/LICENSE) ·
  [WIDER Face, CC BY-NC-ND](http://shuoyang1213.me/WIDERFACE/)
- [InsightFace](https://github.com/deepinsight/insightface)
- [MediaPipe Face Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/face_landmarker) ·
  [espejo de la comunidad en Hugging Face](https://huggingface.co/litert-community/MediaPipe-FaceLandmarker) (declara `apache-2.0`; no es de Google) ·
  [licencia del código de MediaPipe](https://github.com/google-ai-edge/mediapipe/blob/master/LICENSE)
