# Datasets de somnolencia

Qué son, para qué sirven, qué permite su licencia, y el estado de cada solicitud.

Verificado contra las fuentes oficiales el **3 de diciembre de 2026**.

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
| **MRL Eye** | IR, recortes de ojo | — | ~85k imágenes | Descarga directa |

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
que queda valioso son las etiquetas KSS con polisomnografía. Hay que confirmar qué trae hoy antes de
contar con él para imagen.

### UTA-RLDD — somnolencia real, no actuada

60 participantes, 3 videos cada uno (alerta, vigilancia baja, somnoliento), ~30 h de RGB grabado por los
propios sujetos con su celular o webcam. 51 hombres y 9 mujeres, de 20 a 59 años.

El dato más útil de este dataset no es su tamaño: **observadores humanos clasificando esos videos
acertaron menos del 60%.** Esa es la medida real de dificultad de la detección temprana, y es el contexto
que falta cuando un paper reporta 97–98%.

### MRL Eye — para la cabeza de estado de ojo

Recortes de ojo abierto y cerrado en IR. No sirve para somnolencia por sí solo; sirve para entrenar y
medir el clasificador de estado de ojo, que es una de las cabezas especializadas de la etapa 2.

---

## 3. El problema de licencia, que define cómo se usan

**Todos son de licencia académica o de investigación.** La de DROZY lo dice explícitamente: uso para
investigación y evaluación, **prohibido el desarrollo de producto comercial**. DMD se publica "para uso
académico y científico". NTHU-DDD va bajo acuerdo de licencia que hay que leer completo antes de firmar.

Nosotros estamos construyendo un producto comercial. La línea que sale de ahí:

> Estos datasets sirven para **medir y comparar**: construir el arnés, fijar la línea base, saber si una
> versión es mejor que la anterior. **No** para entrenar los pesos que se venden.
>
> Lo que se vende se entrena con **nuestro propio conjunto de oro**, grabado con la cámara IR
> definitiva, con consentimiento, y tratado como dato biométrico bajo la Ley 1581.

Esa separación ya estaba en el plan por una razón técnica — el dato de entrenamiento tiene que venir de
la misma cámara que verá en producción — y ahora tiene también una razón legal. Las dos apuntan al mismo
lado.

**Incluso el uso para medir hay que verificarlo.** Si una licencia prohíbe el benchmarking con fines
comerciales, es mejor saberlo antes de construir el arnés encima.

---

## 4. Lo que no puedo hacer yo

Tres cosas, y ninguna es un detalle de permisos:

1. **No puedo enviar correo.** No hay herramienta de correo en esta sesión.
2. **No puedo firmar un acuerdo de licencia.** Es un compromiso legal y lo firma una persona.
3. **No puedo declarar una afiliación.** Decir "soy de la universidad X" sin serlo es una
   tergiversación en un trámite legal, y además quedaría escrito con tu nombre.

Lo que sigue está listo para enviar. Faltan sólo los datos marcados con «...».

---

## 5. Solicitud a NTHU-DDD

**Pasos:** llenar el *Dataset License Agreement* de la página oficial, firmarlo, y enviarlo adjunto.

- **Para:** `cvlablai636@my.nthu.edu.tw`
- **Asunto:** `Dataset on Driver Drowsiness Detection from Video`

Borrador del cuerpo, en inglés:

```
Dear NTHU Computer Vision Lab,

I am writing to request access to the Driver Drowsiness Detection (DDD) dataset.

Requester:    «nombre legal completo»
Affiliation:  «afiliación — ver nota abajo»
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

## 6. Solicitud a DMD (Vicomtech)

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

## 7. Descargas directas

No requieren solicitud. Van fuera del repositorio — `data/` está en `.gitignore`.

```
data/
  nthu-ddd/
  dmd/
  uta-rldd/
  mrl-eye/
  licencias/     ← acuerdos firmados y términos aceptados, nunca en git
```

- **UTA-RLDD:** `sites.google.com/view/utarldd/home`. Son ~30 h de video; conviene bajarlo cuando haya
  arnés que lo consuma, no antes.
- **MRL Eye:** pequeño y útil desde el primer día para la cabeza de estado de ojo.

---

## 8. Registro de solicitudes

Se llena a medida que se envían. Sin fecha anotada, el criterio de salida de 0.6 no se cumple.

| Dataset | Enviada | Estado | Licencia permite | Notas |
|---|---|---|---|---|
| NTHU-DDD | — | Borrador listo | Por confirmar | Pregunta explícita por uso comercial |
| DMD | — | Borrador listo | Por confirmar | "Academic and scientific use" |
| DROZY | — | No solicitada | **No comercial** | Sin NIR crudo en el release público |
| UTA-RLDD | — | Descarga directa | Por verificar | Bajar cuando haya arnés |
| MRL Eye | — | Descarga directa | Por verificar | Útil desde el primer día |

---

## Fuentes

- [NTHU-DDD, página oficial](http://cv.cs.nthu.edu.tw/php/callforpaper/datasets/DDD/)
- [DMD, sitio oficial](https://dmd.vicomtech.org/) · [proceso de descarga](https://www.vicomtech.org/en/news/detail/562_vicomtech-develops-the-driver-monitoring-dataset-dmd-an-opensource-driver-monitoring-system-now-available-for-academic-and-scientific-use) · [paper](https://arxiv.org/html/2008.12085v1)
- [DROZY](https://www.drozy.ulg.ac.be/) · [acuerdo de licencia](https://orbi.uliege.be/bitstream/2268/191620/5/DROZY-LicenseAgreement-20180718.pdf)
- [UTA-RLDD](https://sites.google.com/view/utarldd/home) · [paper](https://arxiv.org/pdf/1904.07312)
