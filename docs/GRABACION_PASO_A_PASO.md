# Grabación de los seis clips — paso a paso

Hoja de campo para tener abierta mientras grabas. Es la versión ejecutable de
[`GRABACION.md`](GRABACION.md); el **por qué** de cada requisito está allá, acá sólo está el **qué hacer**,
en orden.

Tiempo total: unos 20 minutos de grabación, más 10 de preparación la primera vez.

Lo que desbloquea: el paso 4 de la fase 1 —la línea base geométrica— y el conjunto fijo de clips de CI.

---

## Antes de empezar

- [ ] Estás en `/Users/thomasosorio/Documents/SWQ`
- [ ] El Mac está enchufado (veinte minutos de cámara y `libx264` se comen la batería)
- [ ] No hay ventana a tu espalda, al menos para los dos clips de día
- [ ] Tienes reloj a la vista, o cuentas mentalmente, para medir los cierres
- [ ] Tienes tus gafas a mano (clip 4) y algo con qué tapar la lente (clip 6)

---

## Paso 1 · Instalar ffmpeg

Una sola vez, unos tres minutos.

```
brew install ffmpeg
```

Escríbelo con `!` adelante en el prompt de Claude Code y se ejecuta en la sesión:
`! brew install ffmpeg`

**Por qué ffmpeg y no QuickTime:** QuickTime y Photo Booth graban a frame rate **variable**. Las marcas de
etiquetado se escriben en milisegundos y se convierten a cuadros con `ms = round(cuadro * 1000 / fps)`.
Con frame rate variable esa cuenta miente, y miente más cuanto más avanza el clip. Un clip así hay que
volverlo a grabar.

---

## Paso 2 · Averiguar el número de tu cámara

```
ffmpeg -f avfoundation -list_devices true -i ""
```

Imprime una lista como `[0] FaceTime HD Camera`. Ese número es el que va en `-i "0"` de ahora en adelante.
Si tienes más de una cámara y no es obvio cuál es, pásame la salida.

---

## Paso 3 · La prueba de diez segundos

**No te saltes este paso.** Graba diez segundos y verifícalos antes de grabar los veinte minutos. Si la
cámara no acepta la combinación de tamaño y frame rate, es mejor descubrirlo ahora.

```
mkdir -p data/clips

ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i "0" -t 00:00:10 \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -r 30 -fps_mode cfr -an \
  /tmp/prueba.mp4
```

Y ahora la verificación:

```
ffprobe -v error -select_streams v:0 \
  -show_entries stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,pix_fmt \
  -show_entries format=duration \
  -of default=noprint_wrappers=1 /tmp/prueba.mp4
```

Tiene que decir:

| Campo | Valor esperado |
|---|---|
| `width` / `height` | `1280` / `720` |
| `r_frame_rate` | `30/1` |
| `avg_frame_rate` | `30/1` — **igual al anterior** |
| `pix_fmt` | `yuv420p` |
| `duration` | cerca de `10.0` |

- **Si `r_frame_rate` y `avg_frame_rate` difieren:** el clip es de frame rate variable. Pásame la salida.
- **Si ffmpeg falló diciendo que no soporta ese tamaño o frame rate:** te imprime la lista de los que sí
  soporta. Pásamela y te armo el comando con una combinación válida de 30 fps o más.
- **Si macOS no pidió permiso de cámara:** Ajustes → Privacidad y seguridad → Cámara, y habilita la
  Terminal. Sin eso ffmpeg graba un video negro sin quejarse.

Con `r_frame_rate` y `avg_frame_rate` iguales, sigue.

---

## Paso 4 · El encuadre, igual en los seis clips

| | |
|---|---|
| Distancia | cara a 60–80 cm de la cámara |
| Altura | cámara **por debajo del nivel de los ojos** |
| Ángulo | **20–30° al costado**, no de frente |

Esa es la geometría de una cámara de cabina: va montada abajo, en la columna del volante o el tablero, y
nunca de frente. Una cara centrada y mirando al lente es más fácil que la realidad, y el número que mida
el arnés saldría optimista — y un número optimista es peor que no tener número.

Para `camara-mal-01` el encuadre es otro, y está en su fila.

---

## Paso 5 · Los seis clips

Un comando por clip. **Entre un clip y otro sólo cambian dos cosas:** el `-t` (duración) y el nombre del
archivo al final. Todo lo demás se copia igual.

Corta solo al llegar al tiempo; si quieres cortar antes, `q`.

### 1 · `dia-01` — 4 min — **no haces nada**

```
ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i "0" -t 00:04:00 \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -r 30 -fps_mode cfr -an \
  data/clips/dia-01.mp4
```

Luz de día, sin gafas, mirando al frente, parpadeando normal, con alguna mirada a un espejo retrovisor
imaginario.

Es el clip más valioso de los seis, y el más fácil de arruinar: **no te quedes quieto sin parpadear.** El
parpadeo natural es exactamente lo que el detector no debe contar como somnolencia, y este clip es el
denominador de las falsas alarmas por hora. Un clip de cuatro minutos donde no pasa nada natural no sirve
de denominador.

- [ ] Grabado

### 2 · `dia-02` — 4 min — seis cierres y cuatro miradas fuera

```
ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i "0" -t 00:04:00 \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -r 30 -fps_mode cfr -an \
  data/clips/dia-02.mp4
```

**Seis cierres de ojos:** dos de ~1 s, dos de ~2 s, dos de ~3 s. Separados **veinte segundos o más** entre
sí: dos cierres pegados cuentan como un episodio solo, y entonces en vez de seis mediciones tienes tres.

**Cuatro miradas fuera de la vía** de unos 3 s: al regazo, al celular, al costado, al asiento del lado.

Si te salen de 1,2 s en vez de 1 s no importa: el etiquetado mide lo que pasó, no lo que querías hacer. Lo
que sí importa es que haya **duraciones distintas** y que estén **separados**.

- [ ] Grabado

### 3 · `noche-01` — 3 min — a oscuras

```
ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i "0" -t 00:03:00 \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -r 30 -fps_mode cfr -an \
  data/clips/noche-01.mp4
```

Luz apagada, sólo la de la pantalla. Tres cierres de ~2 s, separados.

Acá es donde la cámara visible se cae, y **eso es el resultado que se busca**: es el argumento con número
para el infrarrojo de la fase 6. Si sale mal, salió bien.

- [ ] Grabado

### 4 · `gafas-01` — 3 min — con gafas

```
ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i "0" -t 00:03:00 \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -r 30 -fps_mode cfr -an \
  data/clips/gafas-01.mp4
```

Con tus gafas de verdad, no unas prestadas. Tres cierres de ~2 s, y además **mueve la cabeza despacio de
lado a lado** para que el reflejo barra los lentes y tape el párpado.

- [ ] Grabado

### 5 · `camara-mal-01` — 3 min — cámara mal puesta

```
ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i "0" -t 00:03:00 \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -r 30 -fps_mode cfr -an \
  data/clips/camara-mal-01.mp4
```

Cámara **baja y a unos 45°**, con la cara medio fuera del cuadro. Tres cierres de ~2 s.

Es el caso más común de una instalación real: el equipo mal montado. Que la cara quede medio fuera del
cuadro es el punto, no un error.

- [ ] Grabado

### 6 · `tapada-01` — 3 min — lente tapada en el minuto 2

```
ffmpeg -f avfoundation -framerate 30 -video_size 1280x720 -i "0" -t 00:03:00 \
  -c:v libx264 -preset veryfast -crf 20 -pix_fmt yuv420p -r 30 -fps_mode cfr -an \
  data/clips/tapada-01.mp4
```

Minuto 1 normal. Minuto 2 tapando la lente con el dedo o un papel. Minuto 3 normal otra vez.

Prueba que el detector diga `no_face` en vez de inventar un rostro, y que la cobertura del ADR 016 lo
refleje — que es la diferencia entre un clip difícil y una cámara ciega.

- [ ] Grabado

### Opcional · `contraluz-01` — 3 min

Si sobra tiempo: lo mismo que `dia-01` pero con una ventana a la espalda. Es la otra falla de instalación
frecuente, y rompe la exposición, no la geometría.

---

## Paso 6 · Verificar los seis

```
for clip in dia-01 dia-02 noche-01 gafas-01 camara-mal-01 tapada-01; do
  echo "--- $clip"
  ffprobe -v error -select_streams v:0 \
    -show_entries stream=width,height,r_frame_rate,avg_frame_rate,nb_frames,pix_fmt \
    -show_entries format=duration \
    -of default=noprint_wrappers=1 "data/clips/$clip.mp4"
done
```

Pégame la salida completa. Yo compruebo clip por clip que `r_frame_rate` y `avg_frame_rate` coincidan, y
anoto duración, resolución y fps reales en la cabecera de cada hoja de marcas — esos tres números tienen que
quedar escritos al lado de las marcas, porque sin ellos la conversión de milisegundos a cuadros no se puede
rehacer.

---

## Tres cosas que no tienes que hacer

**No hagas `git add` de los videos.** `data/`, `*.mp4`, `*.mov` y `*.avi` ya están en `.gitignore`. El video
es tu cara, que es dato biométrico sensible bajo la Ley 1581 de 2012: se queda en tu disco, no entra al
repositorio y no se sube a ningún servicio. Lo que se versiona son la hoja de marcas y la anotación
derivada, que pesan kilobytes y son lo único que hace falta para rehacer la medición.

**No uses QuickTime ni Photo Booth.** Frame rate variable. Ver el paso 1.

**No llenes la planilla KSS para estos seis.** Esa planilla es sólo para una sesión grabada de verdad
cansado, y se llena **durante** la grabación, cada diez minutos, no después. Ver el anexo.

---

## Anexo · Si alguna vez te grabas de verdad cansado

Es la única forma legítima de que un clip propio tenga somnolencia de referencia: grabarse tarde, después
de un día largo, llenando la planilla **cada diez minutos mientras la cámara corre**. Reconstruida de
memoria al otro día no vale, y el convertidor de `ETIQUETADO.md` §2 se niega a aceptar una marca
`somnolencia` sin fuente declarada.

Archivo `marcas/cansado-01-kss.txt`:

```
# clip: cansado-01
# escala: KSS 1-9 (Akerstedt y Gillberg, 1990)

minuto  kss
0       6
10      7
20      7
30      8
```

La escala de Karolinska tiene **nueve** puntos:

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

`alert` no es una detección: el contrato no lo admite. Un clip grabado despierto simplemente no lleva
marcas de somnolencia, y eso no es una carencia del clip.

---

## Qué sigue, cuando los tengas

1. Me pasas la salida del paso 6 y verifico los seis.
2. Etiquetas, con un lector que avance **cuadro a cuadro** — VLC lo hace con la tecla `e`. Arrastrar una
   barra no da los 33 ms de resolución que pide marcar el comienzo de un cierre. El criterio de qué se marca
   está en [`ETIQUETADO.md`](ETIQUETADO.md).
3. `python -m swq_detector.harness etiquetar` convierte la hoja de marcas en la anotación, y el paso 4 de la
   fase 1 arranca.

Y queda abierta la decisión del **segundo etiquetador**, que es lo único que puede sacar la tolerancia del
ADR 019 de estar elegida a ojo. Ojo con la trampa: tú actuaste los cierres, así que **no puedes ser uno de
los dos etiquetadores de tus propios clips** — sabes dónde están. Para esa medición conviene más UTA-RLDD,
que es somnolencia real y de descarga directa.
