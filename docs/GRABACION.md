# Protocolo de grabación propia

Cómo grabar los clips de webcam que necesita el paso 4 de la fase 1. Escrito el 5 de diciembre de 2026.

Esto existe por una razón concreta: **grabar mal cuesta volver a grabar.** Un clip a frame rate variable no
se puede etiquetar por milisegundo, uno a 15 fps no permite medir la velocidad de apertura del párpado, y uno
donde nunca pasa nada natural no sirve de denominador. Las tres cosas se arreglan antes de grabar y no
después.

El criterio de qué se marca está en [`ETIQUETADO.md`](ETIQUETADO.md); esto es el paso anterior, el de
producir el material que se va a marcar.

**Para grabar, no leas esto:** lee [`GRABACION_PASO_A_PASO.md`](GRABACION_PASO_A_PASO.md), que es la hoja de
campo —los comandos en orden, con casillas— y se imprime con
`python3 scripts/hacer_pdf.py docs/GRABACION_PASO_A_PASO.md`. Este archivo es el porqué: lo que hay que
entender una vez, y volver a mirar cuando algo no cuadre.

---

## 1. Para qué sirven estos clips, y para qué no

| Sirven | No sirven |
|---|---|
| Línea base geométrica: ¿encuentra la cara, sigue los ojos, calcula EAR y PERCLOS, sobrevive a la noche, a las gafas y a la cámara mal puesta? | **Somnolencia de referencia.** Actuar sueño no es tener sueño |
| Conjunto fijo de clips de CI: que las cifras no se muevan entre corridas | Afirmar una tasa de detección de somnolencia |
| Falsas alarmas por hora, sobre un clip donde no pasa nada | Reemplazar la grabación en carro de la fase 6 |

Un cierre de párpado actuado **es** un cierre de párpado: la cámara no distingue el motivo, y lo que se mide
acá es geometría. Un nivel de somnolencia actuado no es nada, y por eso `ETIQUETADO.md` §2 se niega a aceptar
una marca `somnolencia` sin una fuente declarada. Estos clips se etiquetan con `cierre`, `mirada`,
`conduccion` y `perclos`, y con `somnolencia` **sólo** si se grabaron de verdad cansado y con la planilla de
§5 llena.

Dos consecuencias que conviene decir en voz alta:

- **No hay vehículo.** La marca `conduccion` define el denominador de kilómetros y de horas de conducción, y
  acá no hay viaje. Se marca el clip entero como `conduccion` por convención, y el manifiesto de la corrida
  dice que es un banco de escritorio. Sin eso, una de las dos tasas del ADR 016 queda dividiendo por cero.
- **Es tu cara, que es dato biométrico.** El video no entra al repositorio (§6). Y si alguna vez se graba a
  otra persona, hace falta su autorización previa, expresa e informada: la Ley 1581 de 2012 trata el dato
  biométrico como sensible, y eso no se arregla después (`ARQUITECTURA.md` §9).

---

## 2. Lo que el clip tiene que cumplir

| Requisito | Valor | Por qué |
|---|---|---|
| Frame rate | **30 fps mínimo**, 60 si la cámara lo da | Por debajo de 30, un parpadeo son dos cuadros y la velocidad de apertura del párpado no se puede medir (`ETIQUETADO.md` §6). La anotación lo sabe: `permite_velocidad_de_apertura` |
| Frame rate **constante** | obligatorio | Las marcas se escriben en milisegundos y se convierten a cuadros con `ms = round(cuadro * 1000 / fps)`. Con frame rate variable esa cuenta miente, y miente más cuanto más avanza el clip |
| Resolución | 1280×720 | Sobra. Más resolución es más disco y ninguna señal nueva |
| Audio | **ninguno** | No se usa, y es un dato personal menos |
| Códec | H.264, `yuv420p` | Lo que todo lector abre sin pensar |
| Duración | 3 a 5 minutos | La ventana de PERCLOS es de 60 s: un clip de 40 s no tiene ni una ventana completa. Y más de cinco minutos es más de lo que alguien etiqueta cuadro a cuadro sin cansarse |
| Encuadre | cara a 60–80 cm, cámara **por debajo del nivel de los ojos y unos 20–30° al costado** | Es la geometría de una cámara de cabina. Una cara centrada y de frente es más fácil que la realidad, y el número saldría optimista |
| Luz | para `dia-01`, sin ventana a la espalda | El contraluz es un caso aparte y tiene su propio clip opcional |

---

## 3. Cómo grabar en macOS

QuickTime Player y Photo Booth graban a **frame rate variable**. Sirven si después se re-encodea, pero es un
paso de más y un clip que se olvida de convertir es un clip que miente. Más corto es grabar con `ffmpeg`
directo, que da frame rate constante desde el principio.

```bash
brew install ffmpeg
```

**Ver qué cámaras hay** (el índice de la FaceTime suele ser `0`):

```bash
ffmpeg -f avfoundation -list_devices true -i ""
```

**Grabar un clip de cuatro minutos:**

```bash
ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i "0" \
  -t 00:04:00 \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p \
  -r 30 -fps_mode cfr -an \
  data/clips/dia-01.mp4
```

- `-t 00:04:00` corta solo a los cuatro minutos; también se puede cortar con `q`.
- `-fps_mode cfr` es lo que fuerza el frame rate constante. En ffmpeg anterior a la 5 se llama `-vsync cfr`.
- `-an` quita el audio.
- Si la cámara no acepta esa combinación de tamaño y frame rate, ffmpeg falla **y lista las que sí acepta**.
  Se toma una de ésas, con 30 fps o más, y se anota el valor real en la cabecera `fps` de la hoja de marcas.

**Verificar el clip antes de darlo por bueno:**

```bash
ffprobe -v error -select_streams v:0 \
  -show_entries stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,pix_fmt \
  -show_entries format=duration \
  -of default=noprint_wrappers=1 data/clips/dia-01.mp4
```

`r_frame_rate` y `avg_frame_rate` tienen que dar lo mismo —`30/1` y `30/1`—. Si difieren, el clip es de frame
rate variable y hay que convertirlo:

```bash
ffmpeg -i entrada.mov -r 30 -fps_mode cfr \
  -c:v libx264 -crf 20 -pix_fmt yuv420p -an data/clips/dia-01.mp4
```

`duracion_ms` para la hoja de marcas es `duration × 1000`, redondeado.

---

## 4. Los seis clips

Unos veinte minutos de grabación en total. Los cierres se cuentan con reloj: cerrar los ojos «como dos
segundos» da uno de 1,2 s la mitad de las veces, y eso no importa —el etiquetado mide lo que pasó, no lo que
se quiso hacer— pero conviene que haya cierres **de duraciones distintas** y separados entre sí, porque dos
cierres pegados son un episodio solo.

| Clip | Duración | Qué hacer |
|---|---|---|
| `dia-01` | 4 min | **Nada.** Luz de día, sin gafas, mirando al frente, parpadeando normal, con alguna mirada al espejo. Es el clip más valioso: es el denominador de las falsas alarmas por hora. Lo que no hay que hacer es quedarse quieto sin parpadear: el parpadeo natural es exactamente lo que el detector no debe contar |
| `dia-02` | 4 min | Seis cierres —dos de ~1 s, dos de ~2 s, dos de ~3 s—, separados por veinte segundos o más. Y cuatro miradas fuera de la vía de unos 3 s: al regazo, al celular, al costado |
| `noche-01` | 3 min | A oscuras, sólo con la luz de la pantalla. Tres cierres de ~2 s. Acá es donde la cámara visible se cae, y eso es el resultado que se busca: es el argumento del infrarrojo de la fase 6 |
| `gafas-01` | 3 min | Con tus gafas de verdad. Tres cierres de ~2 s, y además mover la cabeza despacio de lado a lado para que el reflejo barra los lentes y tape el párpado |
| `camara-mal-01` | 3 min | Cámara baja y a unos 45°, con la cara medio fuera del cuadro. Tres cierres de ~2 s. Prueba el caso más común en una instalación real: el equipo mal montado |
| `tapada-01` | 3 min | Un minuto normal, un minuto con la lente tapada con el dedo o un papel, un minuto normal otra vez. Prueba que el detector diga `no_face` en vez de inventar, y que la cobertura del ADR 016 lo refleje |

Opcional, si sobra tiempo: `contraluz-01`, con una ventana a la espalda. Es la otra falla de instalación
frecuente y rompe la exposición, no la geometría.

---

## 5. La planilla KSS, sólo para la sesión de cansancio real

Hay una forma legítima de que un clip propio tenga somnolencia de referencia: grabarse **de verdad cansado**
—tarde, después de un día largo— llenando esta planilla **cada diez minutos durante la grabación**, no
después. Lo que la vuelve una fuente es que se responde en el momento; reconstruida de memoria al otro día no
vale, y `ETIQUETADO.md` §2 pide declarar la fuente en la cabecera `fuente_somnolencia`.

La escala de Karolinska (KSS) tiene **nueve puntos**:

| KSS | Qué significa | Nivel del contrato |
|---|---|---|
| 1 | Extremadamente alerta | `alert` |
| 2 | Muy alerta | `alert` |
| 3 | Alerta | `alert` |
| 4 | Bastante alerta | `mild` |
| 5 | Ni alerta ni somnoliento | `mild` |
| 6 | Algunas señales de somnolencia | `moderate` |
| 7 | Somnoliento, pero sin esfuerzo por mantenerme despierto | `moderate` |
| 8 | Somnoliento, con algo de esfuerzo por mantenerme despierto | `severe` |
| 9 | Extremadamente somnoliento, luchando contra el sueño | `severe` |

El mapeo a los cuatro niveles del contrato está en `contracts/swq_contracts/enums.py`. `alert` **no es una
detección**: el contrato no lo admite, así que un clip grabado despierto simplemente no lleva marcas de
somnolencia.

La planilla es un archivo de texto al lado del clip, `marcas/<clip>-kss.txt`:

```
# clip: cansado-01
# escala: KSS 1-9 (Akerstedt y Gillberg, 1990)

minuto  kss
0       6
10      7
20      7
30      8
```

De ahí salen los tramos `somnolencia` de la hoja de marcas: cada respuesta vale para los diez minutos que
siguen, y la cabecera de la hoja queda `fuente_somnolencia: KSS autoevaluado cada 10 min`.

---

## 6. Dónde van los archivos

```
data/clips/<clip>.mp4                            el video, FUERA del repositorio
marcas/<clip>-<etiquetador>.txt                  la hoja de marcas, en el repositorio
marcas/<clip>-kss.txt                            la planilla, si hubo
detector/tests/corridas/<clip>/anotacion.json    la anotación derivada, en el repositorio
```

`data/`, `clips/`, `*.mp4`, `*.mov` y `*.avi` están en `.gitignore`: **el video no entra a git y no se sube
a ningún servicio.** Lo que se versiona son la hoja y la anotación, que pesan kilobytes y son lo único que
hace falta para rehacer la medición. Un clip sin su hoja es una anotación que nadie puede volver a derivar.

Y después de grabar, para etiquetar hace falta un lector que avance **cuadro a cuadro**: VLC lo hace con la
tecla `e`. Arrastrar una barra no da los 33 ms de resolución que pide marcar el comienzo de un cierre.
