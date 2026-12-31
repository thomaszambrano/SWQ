# Re-evaluación de arquitectura: software de seguridad vial para flotas

Documento de decisión, 24 de noviembre de 2026. Complementa `CONTEXTO.md`, que cuenta de dónde venimos.
Aquí se re-evalúa cada capa desde cero: detección, datos en el equipo, transporte, backend, modelo de datos,
consola y operación. Cada capa trae opciones reales, una recomendación y el motivo.

Base de la revisión: lectura del backend `arriero-backend-supabase/backend` (4.376 líneas de código propio,
sin contar el `.venv`), del esquema SQL y de los roles de Postgres.

---

## 0. Qué cambia de fondo

El producto anterior era **un detector con una pantalla**. El nuevo es **un sistema de casos alimentado por un detector medible**.
De ahí salen cuatro invariantes que mandan sobre todas las decisiones técnicas. Cuando una herramienta choca con uno de
estos, se descarta la herramienta.

1. **El evento es un hecho inmutable con dueño.** No es un estado de pantalla ni una fila que se sobrescribe.
   Nace en el equipo con un identificador propio, se transporta, se agrupa en un caso y alguien lo cierra.
2. **Nada se pierde.** El equipo es la fuente de verdad temporal y guarda hasta que el servidor confirma.
   El servidor es idempotente. Sin esto, la carretera sin señal nos borra la evidencia, como pasó antes.
3. **Toda detección es medible.** Cada evento viaja con la versión del detector y de los umbrales que lo produjeron.
   Sin eso no se puede validar, y sin validación no hay producto: el anterior nunca se midió contra nada.
4. **La identidad es del equipo, no de la persona.** El equipo fijo en cabina tiene credencial propia.
   Quién maneja es un atributo del turno, no la llave de autenticación. Esto cierra de una vez el hueco de
   la llave pública que escribía la posición de cualquier camión.

Y una regla de privacidad que es también una restricción de arquitectura: **el video no sale del equipo**.
Sale la métrica. Lo discutible es si guardamos un clip corto cifrado en el equipo, que solo sube si un
despachador lo pide para un caso abierto. Ver §9.

---

## 1. Capa de detección

### Diagnóstico del enfoque anterior

El problema no era MediaPipe. Era que **la decisión vivía en un puntaje inventado** (sumar puntos por segundo,
decaer 10 por segundo, alarma en 70) sin ninguna definición externa contra la cual calibrar. Un puntaje así no
se puede validar, no se puede explicar a un cliente y no se puede comparar entre versiones. Cada ajuste de
falsos positivos era a ciegas.

### El cambio de fondo: medir algo que ya está definido

En vez de un puntaje propio, el detector produce **métricas con nombre y definición pública**:

- **PERCLOS** (proporción de tiempo con el ojo cerrado por encima del 80% en una ventana de 30 o 60 s).
  Es la métrica de referencia del sector y está aprobada por la NHTSA como señal conductual de somnolencia.
- **Microsueño**: cierre continuo por encima de un umbral corto (800 ms a 1,5 s), no de 3 a 4 segundos.
  A 90 km/h, cada segundo son 25 metros.
- **Dinámica de parpadeo**: duración del parpadeo y velocidad de apertura, no la frecuencia a secas.
  "5 parpadeos en 20 s" era una frecuencia normal y por eso disparaba falsas alarmas.
- **Pose de cabeza y mirada** para distracción, con la vía como referencia, no el ángulo absoluto.
- **Ausencia de rostro y cámara obstruida** como métricas de primera clase (§1.4).

Encima de eso, el objetivo de calibración es la **escala KSS** (Karolinska Sleepiness Scale), porque es lo que
usa la regulación europea: el reglamento de DDAW exige avisar en KSS 8 o más, y permite avisar en KSS 7.
No estamos obligados a cumplirlo en Colombia, pero es el único umbral con autoridad que existe hoy, y tenerlo
como objetivo nos da algo que el producto anterior no tenía: **una definición de "funciona"**. Además, la obligación
europea de ADDW (distracción) entró en julio de 2026, así que la industria ya se está midiendo contra esto.

### 1.1 Opciones de arquitectura del detector

**A. Heurística geométrica sobre landmarks** (lo de antes, pero nativo)

EAR, MAR, pose desde la matriz de transformación. Cero costo de datos, corre en cualquier equipo, explicable.
Pero el umbral de EAR depende del párpado de cada persona, de las gafas y del ángulo; es justo lo que produjo
los falsos positivos. *Útil como línea base y como respaldo, no como el producto.*

**B. Landmarks + cabezas pequeñas especializadas + modelo temporal** (recomendada)

Tres etapas, cada una reemplazable:
1. **Detección de rostro y landmarks**: MediaPipe Face Landmarker nativo, o SCRFD (InsightFace) + PIPNet si
   MediaPipe falla en IR. Esta pieza se mide y se cambia sin tocar el resto.
2. **Cabezas especializadas** sobre los recortes: clasificador de estado de ojo entrenado con imágenes IR,
   y una red de pose de cabeza (del tipo 6DRepNet) que aguanta ángulos grandes, que es donde la matriz de
   MediaPipe se degrada. Son modelos de pocos MB.
3. **Modelo temporal** (GRU o TCN) sobre una ventana de 30 a 60 s de features: PERCLOS, duración de parpadeo,
   pose, velocidad, horas al volante. La somnolencia es un fenómeno temporal; decidirla cuadro por cuadro fue
   el error conceptual del detector anterior.

Clave: **las features son el contrato**. La etapa 3 se puede entrenar, reemplazar o apagar, y mientras esté
apagada el sistema funciona con reglas sobre las mismas features. Así se empieza a operar sin esperar el modelo.

**C. Modelo video end to end**

Descartada. Necesita mucho más dato del que vamos a tener, no es explicable ante un cliente de transporte
("¿por qué sonó?") y no se puede certificar.

**D. Comprar un SDK comercial de DMS** (Smart Eye, Seeing Machines, Cipia, Jungo)

Hay que evaluarla en serio, no por ideología. Lo que compra: años de datos IR, robustez con gafas y lentes
oscuros, y cumplimiento ya validado. Lo que cuesta: licencia por equipo, caja negra sobre la señal cruda
(el mismo problema que ya decidimos evitar con las cámaras DMS comerciales) y dependencia de un tercero en
el núcleo del producto.
*Recomendación: pedir cotización y una prueba en paralelo, pero como **referencia de calidad** para medir
nuestro detector, no como el motor. Si nuestro detector queda a menos de cierta distancia del comercial,
ganamos; si no, es una salida de emergencia que ya está evaluada.*

### 1.2 Decisión: adaptar, no crear ni comprar

A la pregunta directa de buscar algo hecho, crear o adaptar: **adaptar**.
Componer modelos abiertos existentes (detección, landmarks, pose) y **entrenar solo las cabezas pequeñas**
donde el dato IR propio hace la diferencia, más el modelo temporal. Crear desde cero la detección de rostro no
tiene retorno. Comprar entrega el núcleo a un tercero y nos deja sin señal cruda.

### 1.3 Runtime en el equipo

- **Kotlin nativo, no WebView.** `requestAnimationFrame` dentro de una WebView se pausa cuando la pantalla se
  apaga; eso solo es un detector mientras alguien lo esté mirando.
- **CameraX** con `ImageAnalysis` a frecuencia fija (15 a 30 fps, `STRATEGY_KEEP_ONLY_LATEST`), resolución baja
  para los landmarks y recortes a mayor resolución para las cabezas.
- **Foreground service** con `CAMERA` y `LOCATION`, `WakeLock` parcial y exclusión de optimización de batería.
  El servicio es el dueño del ciclo de vida de la detección, y la UI es solo una vista opcional del servicio.
- **Runtime de inferencia**: LiteRT (el antiguo TensorFlow Lite) con delegado de GPU. Hay que tenerlo claro:
  **NNAPI está deprecado y se empieza a remover en 2027**, así que no se construye nada sobre NNAPI.
  <br>*Corrección del 3 de diciembre de 2026:* la guía de migración del NDK confirma la deprecación —en
  Android 15— pero **no publica fecha de remoción**; el 2027 venía de fuentes secundarias. La decisión de no
  construir sobre NNAPI no cambia. Ver `HARDWARE.md` §3, que además encontró el criterio que decidió el SoC:
  Rockchip no está en la lista de NPU soportadas por LiteRT.
  Como el equipo es fijo y lo elegimos nosotros, podemos ir un paso más allá y compilar para la NPU del SoC
  concreto (QNN en Qualcomm), que en la práctica es la diferencia entre correr todo en el acelerador o que el
  grafo se parta en pedazos y termine más lento que la CPU. Alternativa equivalente: ONNX Runtime Mobile.
  *Decisión que falta: elegir el SoC antes de comprometer el runtime (§11).*
- **Presupuesto explícito**: latencia de extremo a extremo por debajo de 200 ms desde el cuadro hasta el pito,
  y un consumo que no cocine el equipo en una cabina a 40 grados. El throttling térmico es un modo de falla real,
  no una nota al pie: hay que medirlo y reportarlo como salud del equipo.

### 1.4 Los modos de falla que el anterior no tenía

Esto es la mitad del valor de la capa, y es lo que estaba ausente:

| Situación | Antes | Ahora |
|---|---|---|
| No se detecta rostro | Estado `no-face`, puntaje congelado, **silencio** | La ausencia es evento. Si el vehículo está en movimiento y no hay rostro por N segundos, escala igual que la somnolencia |
| Cámara tapada o sucia | Nada | Evento de manipulación. Varianza de la imagen e histograma IR detectan el tapado; se abre caso dirigido al taller, no al conductor |
| Lentes oscuros | Degradación silenciosa | Se declara baja confianza y se cambia a señales de pose y cabeceo |
| Equipo sin señal | Evento perdido | Cola persistente (§2) |
| Pantalla apagada | Detección pausada | Servicio en primer plano |
| Equipo recalentado | Nada | Métrica de salud y evento |

### 1.5 Pito escalonado y confirmación

Tres niveles: aviso suave, aviso fuerte, y escalamiento a la consola si no hay reacción.
**Solo suena con el vehículo en movimiento por encima de un umbral de velocidad.** El sonido es propio, no un meme.
La confirmación del conductor no es solo para callar la alarma: **el tiempo que tarda en confirmar es una señal**
y se guarda en el evento. Un conductor que tarda cada vez más en reaccionar es la mejor predicción que vamos a
tener, y es un dato que el sistema anterior literalmente tiraba a la basura.

### 1.6 El arnés de validación (se construye PRIMERO)

Esta es la inversión de orden más importante respecto al proyecto anterior. **No se escribe el detector antes
que el banco de pruebas.**

- **Grabador**: una app mínima en el equipo real, con la cámara IR real, que graba video crudo más GPS más
  marcas de tiempo. Se usa con conductores reales y con el equipo montado donde va a ir montado.
- **Conjunto de oro**: clips etiquetados, propios, con criterio de etiquetado escrito. Doble etiquetador en una
  parte para medir el acuerdo entre ellos. Sin esto no hay cómo saber si una versión mejoró.
- **Datasets públicos** como complemento, no como sustituto, y verificando licencia y permiso de uso comercial:
  - **NTHU-DDD**: video infrarrojo, 36 personas, escenarios con gafas y de noche. El más cercano a nuestro caso.
  - **DROZY** (ULg): imágenes en infrarrojo cercano con KSS y EEG como verdad de referencia. Pocos sujetos (14),
    pero es la única fuente con etiqueta fisiológica, o sea la que permite calibrar contra KSS.
  - **UTA-RLDD**: unas 30 horas, 60 sujetos, 3 niveles. Es RGB, sirve para el modelo temporal, no para IR.
  - **MRL Eye Dataset**: imágenes IR de ojos abiertos y cerrados. Es lo que entrena la cabeza de estado de ojo.
  - **DMD** (Vicomtech): multimodal con IR, orientado a monitoreo de conductor. Hay que investigarlo mejor.
  Ojo con la comparación entre papers: cada uno usa su propia partición, así que los porcentajes publicados
  (98%, 97%) no son comparables entre sí ni con lo nuestro. Nuestro número es el de nuestro conjunto de oro.
- **Reproducción offline**: el mismo código del detector corre sobre los clips grabados en CI. Un cambio de
  umbral se evalúa en minutos contra todo el histórico, no probándolo en una carretera.
- **Métricas que se reportan en cada versión**: falsas alarmas por hora de conducción (la que mata la adopción),
  latencia de detección en microsueños, PERCLOS contra referencia, cobertura (porcentaje de tiempo con señal
  confiable) y detección en KSS 8 o más.

---

## 2. Capa de datos en el equipo

El equipo deja de ser un cliente que escribe a una base ajena y pasa a ser **un nodo con su propio
almacenamiento y su propia cola**.

- **SQLite (Room) en modo WAL** con dos cosas: un **outbox** de eventos y casos pendientes de envío, y un
  **buffer circular** de telemetría cruda a 1 Hz con tope de tamaño y retención por días.
- **Identificador del evento generado en el equipo** (UUIDv7, ordenable por tiempo). Es la llave de
  idempotencia: el servidor puede recibir el mismo evento diez veces y guardarlo una. Sin esto, reintentar
  es peligroso y por eso el sistema anterior no reintentaba.
- **Secuencia monótona por equipo**, para detectar huecos en el servidor ("falta el evento 1.043 de este equipo").
- **Tiempo**: cada evento lleva la hora del equipo, el tiempo monótono de arranque y la hora del servidor al
  recibir. Así se corrige la deriva del reloj sin perder el orden real de los hechos. Un equipo en cabina pasa
  horas sin red y sin NTP; su reloj va a estar mal y hay que asumirlo.
- **Envío por lotes** con reintento exponencial y tope, y entrega al menos una vez. Si el outbox se llena,
  se descarta primero la telemetría y nunca los eventos.

### Señales nuevas que el equipo tiene que producir

Las ocho que `CONTEXTO.md` §5 identificó como ausentes, con su origen:

| Señal | De dónde sale |
|---|---|
| Velocidad | GPS, y OBD-II por Bluetooth si el vehículo lo permite (más confiable en túnel) |
| Horas continuas al volante | Turno abierto en el equipo, cruzado con movimiento del vehículo |
| Quién maneja | Apertura de turno con identificación del conductor; opcional reconocimiento facial local |
| Cámara tapada o rostro no visible | Detector (§1.4) |
| Reacción a la alerta | Confirmación y su latencia (§1.5) |
| Kilómetros recorridos | Odómetro acumulado en el equipo a partir del GPS, enviado como contador, no como posiciones |
| Salud del equipo | Latido periódico: cámara, GPS, red, batería, temperatura, versión del detector |
| Qué se hizo con el caso | Backend, no el equipo (§6) |

El odómetro acumulado merece una nota: es lo que permite el indicador de **eventos por cada 1.000 km** sin
tener que reconstruir la distancia sumando posiciones en el servidor, que es frágil y caro. El equipo ya sabe
cuánto se movió; que lo diga.

---

## 3. Capa de transporte

### Opciones

| Opción | A favor | En contra |
|---|---|---|
| **HTTPS por lotes (HTTP/2)** | Simple, depurable, atraviesa cualquier red, reusa el backend que ya existe | Sin canal del servidor al equipo; hay que sondear o usar push |
| **MQTT sobre TLS con autenticación mutua** | Hecho para esto: bidireccional, tolera redes malas, barato en bytes | Un broker más que operar (EMQX, HiveMQ), autorización por tópico, una pieza nueva de la cual aprender |
| **gRPC bidireccional** | Tipado fuerte, streaming | Peor en redes móviles inestables, más difícil de inspeccionar |

**Recomendación: HTTPS por lotes para la v1**, con el canal de bajada por FCM (comandos y configuración),
y MQTT en la hoja de ruta cuando haya volumen o haga falta mandar comandos en vivo al equipo.
El motivo es de riesgo: no se aprende un broker y un detector al mismo tiempo. El contrato de ingesta se diseña
para que el cambio a MQTT luego no toque el modelo de datos.

### Identidad del equipo

- Credencial **por equipo** entregada en la instalación (provisioning), guardada en el Keystore de Android con
  respaldo de hardware.
- De ahí se emite un token de vida corta, y la credencial de larga vida nunca viaja en cada request.
- La alternativa fuerte es **mTLS con certificado por equipo**, que además nos deja revocar un equipo robado.
  Vale la pena si el broker MQTT entra.
- **Nada de llave pública compartida.** La anon key de Supabase escribiendo en la base fue el hueco más grave
  del sistema anterior y no vuelve en ninguna forma.

---

## 4. Backend

### 4.1 Qué se rescata del backend de Arriero (y es más de lo que parece)

Lo leí entero. Es el mejor código del proyecto anterior y varias decisiones son mejores que el promedio de
lo que uno ve en producción. Se rescata **el andamiaje, no el dominio**:

- **Dos servicios con roles de login de Postgres distintos y grants a nivel de columna.** Esto es
  least-privilege de verdad, no un comentario en el README: el rol de ingesta tiene `insert, update` sobre
  posiciones y `select` solo de la columna `id`, con el comentario que explica por qué el UPSERT lo necesita.
  Ese nivel de cuidado se conserva tal cual.
- **RLS como segunda barrera** con `set_config('request.jwt.claims', ...)` por transacción, y el helper
  `is_admin()` en `security definer` para no caer en la recursión de policies. Correcto.
- **Atribución por el `sub` del token, nunca por el payload.** `PositionIn` no tiene campo `id` a propósito,
  y está comentado por qué. Es exactamente la postura correcta para un servicio expuesto.
- **`shared/app.py`** como factory, para que sea imposible que un servicio quede sin handlers de error.
- **`shared/middleware.py`**: un solo middleware ASGI puro con request id y log de acceso, con la explicación
  de por qué auth y sesión van por dependencias y no por middleware. Se conserva.
- **Configuración y engine perezosos** (`lru_cache`), que es lo que hace testeable el arranque.
- **Suite de pruebas con testcontainers** sobre Postgres real, incluyendo pruebas de permisos y de realtime.
  Esto es un activo: se adapta al modelo nuevo en vez de reescribirse.
- **El razonamiento sobre `REPLICA IDENTITY` tabla por tabla** en el esquema. Aunque el realtime de Postgres
  salga (§7), el criterio de no inflar el WAL en la tabla más escrita se queda.

Reutilizable casi literal: `shared/` completo (app, auth, db, config, context, middleware, errors, http_errors),
`sql/002_roles.sql` como patrón, y la infraestructura de `tests/conftest.py`.

### 4.2 Qué hay que re-versionar

El andamiaje es bueno; **el dominio está modelado contra el CRM viejo**, y ahí está el trabajo:

- **No existe el caso.** La tabla `alerts` tiene severidad pero no tiene estado, ni asignado, ni acuse, ni
  cierre, ni motivo de cierre. O sea, el backend buenísimo sigue produciendo "alertas que nadie atiende".
  Esto es el corazón del producto nuevo y hay que construirlo.
- **`truck_positions` es una fila viva por conductor, sin histórico.** No se puede calcular kilómetros, ni
  reconstruir qué pasó en los dos minutos antes del evento, ni normalizar por cada 1.000 km. Es la causa raíz
  de que falten la mitad de las señales de §5 del contexto.
- **`drowsiness_events` es un log de cambios de estado**, con un enum que mezcla estados del detector
  (`awake`, `no-face`) con hechos (`drowsy`). Un evento necesita duración, confianza, severidad, velocidad en
  el momento, versión del detector y llave de idempotencia. Nada de eso existe.
- **`alert_type` mezcla niveles**: `somnolencia` y `bostezo` (detección) con `road_blockage` y
  `unscheduled_stop` (operación), y mezcla español con inglés. Hay que separar tipo de detección de tipo de
  incidente operativo, y fijar un idioma (recomendado: inglés en el esquema, español en la interfaz).
- **La ingesta exige un JWT de usuario por conductor** (GoTrue). Para un equipo fijo la identidad es del
  equipo (§3). Hay que rehacer la autenticación de ingesta, no adaptarla.
- **Los agregados se calculan en Python sobre la tabla cruda**, con haversine incluido, en cada request
  (`ops_api/alerts/service.py`). Eso se cae con volumen. Van a vistas materializadas o agregados continuos.
- **El fork completo del monorepo de Supabase** (41 MB) se va, como ya estaba decidido.

### 4.3 Forma del backend: opciones

| Opción | Cuándo tiene sentido |
|---|---|
| **Seguir en FastAPI, dos servicios** | Hoy. El equipo lo conoce, el andamiaje existe y las pruebas existen |
| Reescribir la ingesta en Go o Rust | Solo si el volumen lo pide. Cuenta rápida: 200 vehículos a una posición cada 5 s son 40 req/s. Python aburrido sobra. No hay razón |
| Serverless / funciones | Bien para la consola, mal para conexiones persistentes y colas. No para la ingesta |

**Recomendación: FastAPI, dos servicios, igual que ahora**, con el límite de confianza en el mismo lugar
(la ingesta nunca lee telemetría ajena, la operación nunca fabrica telemetría), y un **tercer componente nuevo**:
un **worker** (ARQ o Celery con Redis) que hace lo que no puede ir en el camino del request: agrupar eventos en
casos, calcular agregados, vencer SLA, mandar notificaciones.

Ese worker es la pieza que convierte eventos en casos, o sea el producto.

> **Corregido al implementarlo:** el worker existe y es el de arriba, pero sin Redis. El `outbox` de §4.4 ya
> es una cola transaccional, y leerlo con `for update skip locked` da la concurrencia sin agregar una segunda
> fuente de verdad. El motivo está en el
> [ADR 029](adr/029-el-worker-lee-el-outbox-de-la-base-no-una-cola-aparte.md), y la regla de agrupación que
> §6 dejaba a medias, en el [ADR 030](adr/030-un-caso-por-turno-y-ventana-y-la-cantidad-sube-un-escalon.md).

### 4.4 Base de datos

- **Postgres administrado** (Neon, Supabase Cloud o RDS). Se va el Supabase self-hosted: operarlo no aporta nada
  al producto y nos costó un fork de 41 MB en el repositorio.
- **Telemetría particionada por tiempo**, con TimescaleDB si el proveedor lo ofrece (hypertable, compresión,
  agregados continuos, retención automática) o con particiones nativas por rango y un cron de retención.
  La telemetría cruda se retiene semanas, no para siempre; los eventos y los casos sí se guardan.
- **Patrón outbox en la base** para publicar al worker, de modo que un evento aceptado no se pierda si el worker
  está caído. Es el mismo principio del outbox del equipo, un nivel más arriba.

---

## 5. Pila elegida, de punta a punta

| Capa | Elección | Alternativa descartada y por qué |
|---|---|---|
| Equipo | Android nativo, Kotlin, CameraX, foreground service | WebView con Capacitor: se pausa, no es un detector |
| Inferencia | LiteRT con GPU, y NPU del SoC elegido | NNAPI: deprecado, se remueve desde 2027 |
| Detección | Landmarks + cabezas IR + modelo temporal, con features como contrato | End to end: no hay dato ni explicabilidad. SDK comercial: se evalúa como referencia |
| Cola local | SQLite (Room) WAL, outbox con UUIDv7 | Escribir directo a la base: fue el error anterior |
| Transporte | HTTPS por lotes + FCM para bajada | MQTT: entra después, cuando haya volumen |
| Identidad del equipo | Credencial por equipo en Keystore, token corto; mTLS después | Llave pública compartida: hueco de seguridad |
| Backend | FastAPI: ingest-api + ops-api + worker | Go/Rust: no hace falta al volumen real |
| Base | Postgres administrado, telemetría particionada | Supabase self-hosted: operación sin retorno |
| Tiempo real a la consola | SSE desde ops-api | Postgres Realtime: acopla el cliente a la base |
| Consola | Next.js + Tailwind, cola de casos como pantalla principal | Mapa en vivo como pantalla central: no es trabajo, es decoración |

---

## 6. Modelo de datos

El cambio conceptual: **telemetría, evento y caso son tres cosas distintas** con tres ciclos de vida distintos.
Antes estaban aplastadas en una tabla de posiciones y un log de estados.

```
vehicles ──┐
devices ───┼── driver_sessions (turno: quién maneja, desde cuándo)
drivers ───┘        │
                    ├── trips (km, duración, horas continuas)
                    │       │
                    │       ├── telemetry_samples   (1 Hz, particionada, retención corta)
                    │       └── detection_events    (inmutable, con versión y confianza)
                    │                │
                    │                └── cases       (lo que alguien atiende y cierra)
                    │                       └── case_activities (auditoría append-only)
                    └── device_health             (latido: cámara, GPS, red, batería, temperatura)
```

### Las piezas que no existían

**`detection_events`** (append-only, nunca se actualiza):
`id` (UUIDv7 del equipo, único: idempotencia), `device_id`, `trip_id`, `driver_session_id`,
`kind` (microsleep, perclos_high, yawn, head_nod, gaze_off_road, no_face, camera_blocked, phone_use),
`severity`, `confidence`, `started_at`, `duration_ms`, `perclos`, `speed_kph`, `lat`, `lng`,
`driver_confirmed_at`, `reaction_ms`, `detector_version`, `thresholds_version`, `clock_skew_ms`.

Las tres últimas son las que permiten validar: sin saber qué versión y qué umbrales produjeron un evento,
comparar dos semanas de datos no significa nada.

**`cases`** (lo que convierte esto en un producto):
`id`, `opened_at`, `severity`, `state` (open, assigned, acknowledged, resolved, closed, auto_closed),
`assigned_to`, `acknowledged_at`, `resolved_at`, `sla_due_at`, `resolution_code`, `cause`, `notes`,
`driver_session_id`, `trip_id`, y la relación con los eventos que lo componen.

**Regla de agrupación** (en el worker, no en la base): los eventos del mismo turno dentro de una ventana de
N minutos se agrupan en un solo caso, y la severidad del caso escala con la cantidad y el tipo.
Esto es lo que evita que el despachador reciba cuarenta alertas de un conductor cansado y no atienda ninguna.
Hay que hacerlo explícito y configurable, porque es la regla que decide si la consola es usable.

**`device_health`**: el latido. Un equipo callado es un problema operativo, y hoy no habría forma de saberlo.
Esto genera casos dirigidos al taller, no al conductor.

**Agregados** (vistas materializadas o agregados continuos), que es donde vive el indicador normalizado:
eventos por cada 1.000 km por conductor, por vehículo y por ruta; tiempo de respuesta promedio por despachador;
tasa de confirmación; cobertura del detector. El denominador sale del odómetro del equipo (§2), no de sumar
posiciones.

---

## 7. Consola de despacho

- **Next.js (App Router) con Tailwind.** El CRM anterior era React 18 en JSX con Leaflet y datos mock;
  no se rescata nada salvo aprendizajes.
- **La pantalla principal es la cola de casos abiertos**, ordenada por severidad y por SLA que corre.
  Cada fila tiene una acción: tomar, llamar, cerrar con motivo. El mapa aparece **dentro** del caso, como
  contexto de dónde pasó, no como pantalla de inicio.
- **Tiempo real por SSE desde ops-api**, no por suscripción a la base. Motivo: suscribir el navegador a Postgres
  obliga a que la autorización viva en las policies evaluadas por suscriptor, acopla el cliente al esquema y
  obliga a `REPLICA IDENTITY FULL` en tablas calientes. Con SSE la autorización está en el servicio, donde se
  puede probar.
- **Cero datos falsos.** Si una señal no la produce el detector, no aparece en la interfaz. Los contadores de
  "fuma" y "celular" con datos mock del CRM anterior destruyen la confianza del cliente el día que pregunta.
- Vista de **salud de flota** (equipos callados, cámaras tapadas) y vista de **conductor** con tendencia, que
  es donde el producto deja de ser un pito y empieza a ser gestión de riesgo.

---

## 8. Observabilidad y operación

- **OpenTelemetry** en los tres servicios; el request id ya está resuelto en el middleware que se rescata.
- **Umbrales remotos y versionados.** Los umbrales del detector se despliegan como configuración firmada con
  número de versión, se pueden desplegar por grupo de vehículos y cada evento dice con qué versión nació.
  Esto es lo que permite subir la sensibilidad en un piloto sin recompilar y sin perder la trazabilidad.
  En el sistema anterior los umbrales eran defaults en el código, y malos.
- **Métricas de producto, no solo de sistema**: falsas alarmas por hora por equipo, tiempo de respuesta por
  caso, porcentaje de casos cerrados sin motivo, cobertura del detector por vehículo.
  Un equipo con una tasa de falsas alarmas fuera de rango es un caso de mantenimiento.
- **Despliegue del equipo**: actualización por etapas con capacidad de volver atrás, y el detector versionado
  aparte de la app para poder revertir solo el modelo.

---

## 9. Seguridad y privacidad

- **El video no sale.** La métrica sí. Opción a decidir: clip corto cifrado retenido en el equipo, que solo
  sube si un despachador lo pide para un caso abierto, con registro de quién lo pidió. Resuelve el problema
  real de que hoy el despachador no puede verificar nada, al costo de abrir una puerta que hay que gobernar.
  Mi recomendación es implementarlo con la puerta cerrada por defecto y por configuración del cliente.
- **La cara es dato biométrico.** En Colombia eso cae en la Ley 1581 de 2012 como dato sensible, lo que exige
  autorización previa, expresa e informada del conductor, y define finalidad y retención. Esto no es un trámite
  al final: define el flujo de apertura de turno en el equipo y hay que diseñarlo ahora.
  Hay que escribir la política de tratamiento y la retención antes del primer piloto.
- **Provisioning**: credencial por equipo, en Keystore con respaldo de hardware, revocable.
- **Least-privilege en la base**: se conserva el patrón de roles y grants por columna del backend anterior,
  que es su mejor decisión.
- **Secretos**: no vuelven al repositorio. En `App Iglu` hay cuatro `.env` y una llave `.pem`; el repositorio
  nuevo arranca con gitignore y con un escáner de secretos en CI.

---

## 10. Orden de construcción

La diferencia con el proyecto anterior no es la pila; es el orden. Antes se construyó el detector y nunca se
validó. Ahora el banco de pruebas va primero.

1. **Elegir el equipo** (SoC, cámara IR, montaje) y comprar dos.
2. **Grabador y conjunto de oro**: app de grabación, sesiones con conductores reales, criterio de etiquetado.
3. **Arnés de reproducción offline en CI** con las métricas de §1.6, y la línea base geométrica como primer
   detector que se mide contra él. Aquí ya hay número, antes de escribir el producto.
4. **Contrato de eventos y esquema** (§6), con el equipo escribiendo al outbox local.
5. **Ingesta idempotente** sobre el `shared/` rescatado, con identidad de equipo.
6. **Worker y casos**: la regla de agrupación, SLA y cierre con motivo.
7. **Consola**: cola de casos. Primer piloto utilizable.
8. **Cabezas IR y modelo temporal**, medidos contra el arnés del paso 3.
9. Agregados normalizados, salud de flota, tendencia por conductor.
10. Adaptadores para cámaras DMS comerciales sobre el mismo formato de eventos.

---

## 11. Lo que falta decidir

| Decisión | Por qué bloquea |
|---|---|
| **SoC y cámara IR del equipo** | Define el runtime de inferencia (QNN u otro), el presupuesto térmico y si el 940 nm sirve con gafas |
| Postgres administrado: ¿Timescale disponible? | Define si la telemetría va en hypertable o en particiones nativas |
| Clip de evidencia bajo petición: ¿sí o no? | Afecta privacidad, autorización del conductor y almacenamiento |
| Identificación del conductor: ¿credencial, NFC o reconocimiento facial local? | El reconocimiento facial sube el peso legal del tratamiento de datos |
| ¿Se pide una prueba de un SDM comercial como referencia? | Define contra qué se mide nuestro detector |
| Licencias de los datasets para uso comercial | NTHU-DDD y DMD requieren solicitud; hay que empezar ese trámite ya |

---

## Fuentes consultadas

- PERCLOS y su uso como señal conductual aprobada por la NHTSA: [Improving automatic detection of driver fatigue and distraction](https://arxiv.org/pdf/2401.10213) y [estudio en PMC](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC11055081/)
- Ejemplo de PERCLOS en ventana de 60 s con modo nocturno IR e iluminación 850/940 nm: [DriveAlert](https://github.com/Divyamchopra12/Machine-Learning-Project-drivealert-drowsiness-detection)
- Umbrales KSS de DDAW (aviso obligatorio en KSS 8, opcional en 7): [Optalert](https://www.optalert.com/eu-gsr-ddaw-compliance/), [Smart Eye](https://smarteye.se/blog/what-to-know-about-ddaw-and-addw-systems/), [ULVisions](https://www.ulvisions.com/blog/eu-ddaw-and-addw-regulations.html). Para el texto legal, verificar directamente el Reglamento (UE) 2019/2144 y el Delegado (UE) 2021/1341
- Regulación de monitoreo en cabina y fechas de ADDW: [Anyverse](https://anyverse.ai/in-cabin-monitoring-system-regulation-around-the-globe-all-you-need-to-know/)
- Deprecación de NNAPI y camino a LiteRT con delegado de GPU: [Google Developers Blog](https://developers.googleblog.com/smaller-apps-and-faster-gpu-inference-with-litert-in-google-play-services/), [LiteRT issue 969](https://github.com/google-ai-edge/LiteRT/issues/969)
- Compilación anticipada para NPU frente a dispatch genérico: [NPU transformer guide](https://tojohere.dev/blog/npu-transformer-guide.html)
- Datasets (NTHU-DDD, DROZY, UTA-RLDD, MRL Eye, DMD): [A Survey on Drowsiness Detection](https://arxiv.org/pdf/2408.12990), [UTA-RLDD](https://www.researchgate.net/publication/340552544_A_Realistic_Dataset_and_Baseline_Temporal_Model_for_Early_Drowsiness_Detection)
