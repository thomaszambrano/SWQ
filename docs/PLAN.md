# Plan de construcción hasta el MVP

24 de noviembre de 2026. Complementa `ARQUITECTURA.md` (qué se construye y por qué) y `CONTEXTO.md` (de dónde venimos).
Este documento responde otra pregunta: **en qué orden, y qué se puede hacer hoy**.

Supuestos vigentes, confirmados en esta sesión:

- **Equipo de trabajo sin definir.** El plan va en serie para una persona, y marca qué se paraleliza apenas entre alguien más.
- **Sin acceso todavía a vehículo, conductor ni hardware.** Partimos de cero.
- **Sin fecha comprometida.** La prioridad es avanzar lo máximo posible por sesión sin bajar la calidad.

---

## 0. Qué es el MVP

> Un camión con el equipo instalado detecta un microsueño, pita en cabina, el conductor confirma,
> el evento llega a la consola aunque la vía no tenga señal, un despachador toma el caso y lo cierra
> con un motivo, y al final de la semana hay un número de **incidentes por cada 1.000 km
> monitoreados** por conductor, acompañado de su **cobertura de monitoreo**.

La métrica dice *monitoreados* y no *recorridos* por una razón que no es un detalle: si se normaliza
sobre el kilometraje total, un vehículo con la cámara tapada queda con menos incidentes por kilómetro y
**sale premiado en el reporte**. Un indicador que recompensa romper el sensor es peor que no tener
indicador. De la misma regla sale la segunda mitad: una tasa de somnolencia nunca se muestra sin la
cobertura que la produjo, porque 2 incidentes con 95% de cobertura y 2 con 30% no son el mismo dato.

Lo importante de esa frase: **todo menos "el equipo instalado" se puede construir y verificar antes de tener hardware.**
Esa es la idea que organiza el plan. La fuente de eventos durante los primeros meses es un **simulador de equipo**
que reproduce video real y produce eventos reales del contrato. Cuando llegue el hardware, lo único que cambia
es quién manda los eventos.

---

## 1. La restricción de hoy y cómo se rodea

No hay cámara IR, ni cabina, ni conductor. La tentación es esperar. No hace falta:

| Lo que falta | Cómo se rodea mientras tanto | Cuándo se vuelve obligatorio |
|---|---|---|
| Cámara IR y equipo fijo | Teléfono Android de desarrollo con cámara normal; la arquitectura (servicio, cola, inferencia) es idéntica | Fase 6 |
| Video de conductor real | Datasets públicos + grabaciones propias con webcam y en carro particular | Fase 6 |
| Cabina y conductor profesional | No se rodea: se gestiona en paralelo desde la fase 0 | Fase 7 |
| Equipo real mandando eventos | Simulador de equipo que reproduce clips y sube eventos del contrato | Nunca: el simulador se queda como herramienta de prueba |

Dos gestiones arrancan **hoy** porque tienen semanas de espera y no dependen de escribir código:

1. **Solicitar los datasets** NTHU-DDD y DMD (Vicomtech). Requieren formulario y aprobación. MRL Eye y UTA-RLDD
   son de descarga más directa.
2. **Conseguir una flota amiga.** Un transportador, un dueño de un camión, un colectivo. Se necesita en la fase 6
   y conseguirlo toma más de lo que uno cree. Mientras tanto sirve cualquier carro para grabar.

La compra del hardware se investiga en la fase 0 y se compra al final de la fase 2, para que llegue a tiempo
sin inmovilizar plata antes de saber qué métricas necesitamos.

---

## 2. Fases

Cada fase tiene un **criterio de salida verificable**. No se avanza a la siguiente sin cumplirlo. Las duraciones
son de trabajo efectivo de una persona, no de calendario.

La fase 0 está desglosada en subfases porque es la que está en curso. Las demás se desglosan igual al entrar
en ellas: detallar hoy la fase 6 sería inventar precisión que va a cambiar con lo que aprendamos en el camino.

### Fase 0 — Cimientos · ~1 semana

Nada de esto es glamoroso y todo se paga solo. Son seis subfases: tres mecánicas, una de diseño
(la 0.3, que es la que de verdad importa) y dos gestiones externas que no son código.

| Subfase | Entrega | Bloquea a |
|---|---|---|
| 0.1 Repositorio y estructura | Repo vivo con el esqueleto del monorepo | 0.2 |
| 0.2 Herramientas y CI | Lint, pruebas y escáner de secretos en verde | Todo lo demás |
| **0.3 Contrato de eventos v1** | La pieza que desacopla los carriles | Fases 1, 2 y 5 |
| 0.4 ADRs | Las decisiones ya tomadas, registradas | Nada, pero se pierde si se posterga |
| 0.5 Hardware investigado | Comparativa y elección, sin comprar | Fase 6 |
| 0.6 Gestiones externas | Datasets solicitados, flota en búsqueda | Fases 6 y 7 |

Orden: 0.1 y 0.2 de corrido, 0.3 con revisión antes de fijarla, 0.4 en paralelo, y 0.5 con 0.6
corriendo de fondo porque dependen de terceros.

---

#### 0.1 — Repositorio y estructura

**Entrega:** un repositorio donde cada carpeta del monorepo ya existe, aunque esté vacía, para que nadie
tenga que inventar dónde va lo que escribe.

- Repositorio privado `thomaszambrano/SWQ`, rama `main`.
- `.gitignore` que excluye secretos (`.env`, `*.pem`, `*.key`), datasets, pesos de modelos, documentos
  generados y ajustes locales de herramientas.
- `README.md` que apunta a los documentos y enuncia los cinco principios.
- `docs/` con `CONTEXTO.md`, `ARQUITECTURA.md`, `PLAN.md`, `PLAN_ML_DETECCION.md` y `ESTADO.md`.
- Esqueleto de carpetas de §4, cada una con un `README.md` de dos líneas que diga qué vive ahí y qué no.

**Criterio de salida:** la estructura existe en GitHub y no hay ningún archivo suelto en la raíz que debiera
estar en una carpeta.

**Estado: hecho**, salvo el esqueleto de carpetas.

---

#### 0.2 — Herramientas y CI

**Entrega:** que sea mecánicamente difícil romper el repositorio.

Herramientas elegidas, para no volver a discutirlas:

| Ámbito | Herramienta | Por qué esa |
|---|---|---|
| Python: entorno y paquetes | **uv** | Rápido, con workspaces, reemplaza pip, venv y poetry |
| Python: lint y formato | **ruff** | Una herramienta en vez de flake8, isort y black |
| Python: tipos | **mypy** | El contrato de eventos vive o muere por los tipos |
| Python: pruebas | **pytest** + **testcontainers** | El patrón ya probado del backend anterior |
| TypeScript: paquetes | **pnpm** | Workspaces y disco compartido |
| TypeScript: lint y formato | **biome** | Una herramienta en vez de ESLint más Prettier |
| Secretos | **gitleaks** | En pre-commit y en CI |
| CI | **GitHub Actions** | Un workflow, un job por paquete, con caché |

- Hooks de pre-commit: gitleaks primero, después formato y lint, antes de cada commit.
- Workflow de CI que corre en cada push **de cualquier rama** y en cada pull request.
- Plantilla de pull request corta: qué cambia, cómo se probó, qué decisión se tomó.

gitleaks va en los dos lados y con la misma versión. En pre-commit porque un secreto que entra al
historial hay que tratarlo como filtrado y rotarlo aunque se borre en el commit siguiente: es la única
guarda cuyo fallo no se arregla con otro commit. Y en CI porque el pre-commit se puede saltar con
`--no-verify` y porque sólo CI revisa el historial completo. Dos versiones distintas serían dos guardas
distintas, así que una prueba compara el `rev` del pre-commit con el `GITLEAKS_VERSION` del workflow.

CI corre en todas las ramas, no sólo en `main`. Limitado a `main`, una rama de trabajo quedaría sin
revisar hasta abrir el pull request, que es justo cuando ya hay historial que reescribir si apareció un
secreto. El costo es que un push a una rama con pull request abierto dispara dos corridas; se acepta,
porque la falla segura es revisar de más.

El toolchain de TypeScript (pnpm y biome) se configura en **0.3**, no aquí: hoy no hay una sola línea de TS
en el repositorio, y configuración que no se puede ejecutar es configuración que no se puede verificar.
En 0.3 aparecen los tipos generados del contrato, y ahí sí tendrá qué revisar.

**Criterio de salida (verificable, no declarativo):** un commit de prueba que contenga a propósito un error
de lint y una cadena con pinta de credencial es **rechazado** por el pre-commit y por CI. Si no se prueba que
la guarda funciona, no existe.

**Cómo se prueba.** `scripts/verificar_gitleaks.py` es una prueba controlada que corre en dos lugares: en
CI, en el job de secretos, y en local a través de `tests/test_guardas_secretos.py`. Arma un PAT de GitHub
de grano fino **sintético en tiempo de ejecución** y comprueba tres cosas:

1. **Detección.** gitleaks lo rechaza con salida distinta de cero.
2. **Especificidad.** Lo rechaza por la regla `github-fine-grained-pat`, no por una regla de entropía
   genérica. Si se detectara por otro motivo, la prueba no estaría demostrando lo que dice.
3. **Control negativo.** Un archivo inocuo no se marca. Sin esto, un escáner que marcara todo pasaría la
   prueba 1 sin servir para nada.

El token no existe como literal en ningún archivo, y esto no es estética: un archivo de prueba con un
token de forma válida haría fallar al escáner sobre este mismo repositorio, y la salida natural ante eso
sería meterlo en una lista blanca — justo la lista donde después se esconde una fuga de verdad. La regla
de gitleaks es `github_pat_\w{82}` con **entropía mínima 3**, así que un token de relleno tipo `xxxx…` no
sirve: gitleaks lo documenta como falso positivo. El generador recorre un alfabeto de 56 caracteres con
paso coprimo, lo que da ~5,8 bits por carácter, y es determinista.

En CI la prueba controlada corre **antes** de escanear el repositorio. Un informe limpio de una
herramienta mal configurada se ve idéntico a un informe limpio de un repositorio limpio: hay que ganarse
el derecho a confiar en el silencio del escáner.

> **Verificado el 24 de noviembre de 2026.** Se probó el criterio de salida de verdad, con un commit real
> en un clon desechable: un archivo con un error de lint y un PAT sintético. Resultado:
> `Detect hardcoded secrets … Failed`, `leaks found: 1`, `ruff check … Failed`, `git commit` con código 1
> y **ningún commit creado**. También se verificó que la prueba sabe ponerse roja: apuntada a un escáner
> falso que nunca encuentra nada, falla. Una prueba verde que no puede fallar no prueba nada.
>
> Sobre el alcance de la herramienta: gitleaks 8.30 marca llaves privadas, tokens de Slack y Stripe, y los
> PAT de GitHub, incluido el formato fino `github_pat_` (que es justo el que se filtró en el chat ese día).
> No marca un `AKIA…` suelto, y hace bien: un identificador de acceso de AWS no es un secreto por sí mismo.

---

#### 0.3 — Contrato de eventos v1

**Entrega:** la definición única de qué es un evento, generando tipos para los tres lenguajes.

Es la subfase que importa. Permite que el carril de detección y el de plataforma avancen en paralelo sin
pisarse, y es la que evita el bug de tipos que en el sistema anterior hacía desaparecer en silencio los
eventos de "posible fatiga".

**a) Fuente de verdad.** Pydantic v2 como fuente, que exporta JSON Schema, y de ahí se generan los tipos de
TypeScript y de Kotlin. La alternativa seria es Protobuf, que genera los tres lenguajes y versiona mejor,
pero agrega una cadena de herramientas completa, y el transporte decidido es HTTPS con JSON por lotes. Si el
ancho de banda llega a doler, se agrega una codificación binaria sin tocar el modelo.

**b) Tres contratos, no uno.** Lo primero que hay que separar es quién produce qué, porque mezclarlo es
el error que duplica la máquina de estados en dos lugares:

| Capa | Quién la produce | Garantía | Qué lleva |
|---|---|---|---|
| **Señales** | Equipo, continuo | Se puede perder | PERCLOS, parpadeo, pose de cabeza, bostezo, cabeceo, calidad de monitoreo. 1 Hz, ±30 s alrededor del evento |
| **Eventos** | Equipo → servidor | Al menos una vez, idempotente | Lo que el equipo juzgó significativo y lo que hizo en cabina |
| **Casos** | Servidor y consola | Transaccional | Correlación, dueño, cierre con motivo, revisión |

Un ejemplo deja clara la frontera: **el equipo no puede emitir `device_offline`.** Si está desconectado,
no manda nada. Ese hecho sólo puede nacer en el servidor al notar que faltan heartbeats. Lo mismo con el
cierre de un caso: eso es una acción de una persona en la consola, no un evento del dispositivo.

Esta subfase define la capa del medio. Las otras dos la consumen.

**c) El sobre**, común a todos los eventos. Lleva lo que hace confiable al sistema, no lo que describe al
hecho:

| Campo | Para qué |
|---|---|
| `event_id` (UUIDv7) | Llave de idempotencia. El servidor puede recibirlo diez veces y guardarlo una |
| `device_id` | Quién lo produjo. Nunca viene del payload: sale de la credencial |
| `seq` | Secuencia monótona del equipo, para detectar huecos |
| `occurred_at` | Hora del equipo, que va a estar mal |
| `uptime_ms` | Tiempo monótono desde el arranque, que no miente sobre el orden |
| `received_at` | Hora del servidor al recibir |
| `clock_skew_ms` | La deriva calculada, para poder corregir sin perder el dato original |
| `schema_version` | Versión del contrato |
| `detector_version`, `thresholds_version` | Sin esto no se puede comparar una semana contra otra |
| `family` | Permite que un servidor que no conoce un tipo nuevo igual lo clasifique y lo cuente por familia, en vez de guardarlo como un blob opaco |
| `severity` | Transversal: `info`, `warning`, `critical`. La consola puede ordenar y enrutar sin conocer el tipo |
| `shift_id` | El turno. **El conductor se resuelve en el servidor desde acá** |
| `trip_id` | El viaje, nulo en los eventos que son de turno y no de viaje |
| `episode_id` | Agrupación **local** del equipo, para escalar el pito sin conexión. Distinta del caso del servidor |
| `kind` + `payload` | El hecho, discriminado por tipo |

El sobre **no lleva `driver_id`**. La identidad se afirma una sola vez, en `shift_start`, y el servidor
la resuelve desde el turno. Tres razones: el equipo no debería afirmar identidad en cada evento, un turno
marcado con el conductor equivocado se corrige con un `UPDATE` en vez de reescribir el histórico, y el
dato personal queda en una tabla en vez de en millones de filas, que es lo que pide la Ley 1581.

`confidence` y `monitoring_quality` van en el payload de los eventos de detección, no en el sobre: para
un `shift_start` no significan nada, y un campo que viene nulo en diez de diecisiete tipos es ruido.
`severity` sí es transversal porque todo evento tiene una, aunque sea `info`.

**d) Taxonomía v1: 17 tipos en 6 familias.**

| Familia | Tipos |
|---|---|
| **`drowsiness`** | `prolonged_eye_closure`, `perclos_high`, `drowsiness_detected` |
| **`distraction`** | `gaze_off_road` |
| **`observability`** | `monitoring_state_changed` |
| **`interaction`** | `alert_raised`, `alert_escalated`, `alert_acknowledged`, `alert_timeout`, `alert_delivery_failed` |
| **`operation`** | `shift_start`, `shift_end`, `trip_start`, `trip_end`, `odometer_sample` |
| **`health`** | `heartbeat`, `device_fault` |

Cuatro decisiones que explican por qué la lista quedó así:

**Lo observado se separa de lo inferido.** Una cámara observa cierre de párpado; *infiere* somnolencia.
`prolonged_eye_closure` lleva una duración medida, `drowsiness_detected` lleva un nivel y una confianza.
Fundirlos es cómo el sistema anterior terminó con un score de 0 a 100 que no se podía falsificar.

**No hay un tipo `microsleep`.** Desde una cámara nunca se observa un microsueño: se observa un párpado
cerrado. Con el cierre prolongado y el nivel de somnolencia el instante queda completamente descrito, y
agregar un tercer evento simultáneo para el mismo hecho es inflar el conteo. La palabra "microsueño" vive
al nivel del **caso**, que es donde la lee una persona.

**La observabilidad es un solo evento de transición.** `monitoring_state_changed` con `from`, `to` y
`reason` reemplaza a `no_face`, `camera_blocked`, `low_confidence` y a los dos de recuperación. Es
estrictamente más informativo, porque lleva la transición y no sólo el estado, y permite calcular los
**kilómetros no monitoreados** reproduciendo las transiciones. Es la pieza que faltaba: en el sistema
anterior, cuando la cara salía del cuadro el detector se quedaba callado, y silencio era indistinguible
de "todo bien". **Ausencia de detecciones no es ausencia de somnolencia.**

**El bostezo y el cabeceo no son eventos.** Un bostezo aislado no es un incidente. Son señales que
alimentan la inferencia y viajan en la ventana de ±30 s, para poder explicar *por qué* alertó. No toda
detección merece un evento.

Y el ciclo de la alerta queda completo: `alert_timeout` importa porque **que el conductor no responda es
una señal, no una ausencia**. `alert_acknowledged` reemplaza al ambiguo `driver_confirmed`, que no
distinguía entre "confirmó que recibió" y "confirmó que estaba dormido".

Lo que sale de la lista no se pierde, cambia de capa:

| Lo que no es un evento del equipo | A dónde va |
|---|---|
| Bostezo, cabeceo, PERCLOS continuo, tasa de parpadeo, pose, calidad de monitoreo | Señales de telemetría |
| Cierre del caso con motivo, asignación de dueño, revisión | Máquina de estados del caso, en el servidor |
| `device_offline`, `device_online` | Derivados en el servidor de los heartbeats que faltan |
| Inicio y fin de descanso | Iteración siguiente, cuando haya jornada modelada |

**e) Reglas de compatibilidad.**
- Campos nuevos siempre opcionales, con valor por defecto.
- **Un tipo de evento desconocido se guarda crudo, nunca se descarta.** Va a haber equipos viejos con servidor
  nuevo y al revés, y la evidencia de un siniestro no se puede perder por una diferencia de versión.
- Un campo no se reutiliza para otra cosa: se agrega uno nuevo y el viejo se marca obsoleto.

Estas reglas son la razón para empezar con 17 tipos y no con 30: **agregar un tipo es aditivo y seguro**,
así que empezar corto cuesta poco. Empezar largo cuesta real, porque cada tipo necesita esquema de
payload, ejemplos de oro, validación en tres lenguajes y una decisión de qué hace la consola con él. Un
tipo que nadie produce y nadie consume es peso muerto que igual hay que mantener.

**f) Generadores y pruebas.**
- Generación de tipos TypeScript y Kotlin a partir del JSON Schema, en CI.
- Archivos de ejemplo válidos e inválidos, versionados, que las pruebas verifican en los tres lenguajes.
- Prueba de ida y vuelta: serializar y deserializar no pierde ni cambia nada.

El corpus está escrito a mano, no generado desde los modelos. Generado sólo probaría el generador;
escrito a mano, un cambio que rompa el contrato tiene que romper un archivo, y eso se ve en el diff.

**g) Hasta dónde llega cada lenguaje.** Al escribir las pruebas apareció un número que conviene tener
a la vista, porque "validamos contra el esquema" suena a que valida todo:

| Capa | De las 21 reglas, atrapa | Qué se le escapa |
|---|---|---|
| Pydantic, en el servidor | 21 | Nada. Es la puerta |
| JSON Schema (y por lo tanto `ajv` en la consola) | 11 | Todo lo que compara dos campos entre sí |
| kotlinx.serialization, en el equipo | 3 | Rangos, patrones, listas vacías, formatos de fecha |

JSON Schema no puede escribir "`perclos` tiene que superar a `threshold`" ni "la familia tiene que
corresponder al tipo": no hay forma de comparar dos campos. Y kotlinx comprueba forma, no restricciones:
`confidence` en 1,4 es un `Double` perfectamente válido.

Eso no es una grieta, es dónde queda la frontera: **el servidor es la puerta**, y el equipo y la consola
sólo tienen que coincidir en la estructura. Pero tiene dos consecuencias que hay que recordar:

- Cada ejemplo inválido declara su capa (`estructural` o `semantico`), y una prueba verifica que la
  declaración sea cierta. Si una regla cambia de lado, alguien tiene que decidirlo.
- **El equipo no puede detectar que armó un evento inválido** (fase 5). Lo va a encolar y lo va a mandar,
  y el rechazo llega del servidor cuando el hecho ya pasó. Así que un 422 no cuenta como entregado: si la
  cola borra el evento al recibir un 4xx, la evidencia se pierde en el único lugar donde todavía existía.

**Criterio de salida:** los tres lenguajes compilan contra el mismo contrato, los ejemplos inválidos son
rechazados y uno con un tipo desconocido se conserva íntegro.

---

#### 0.4 — Registro de decisiones (ADR)

**Entrega:** que dentro de seis meses se sepa **por qué**, y no solo qué.

Formato corto, un archivo por decisión en `docs/adr/`: contexto, opciones consideradas, decisión,
consecuencia. Media página, no más.

Las decisiones ya tomadas que entran como ADR iniciales:

| ADR | Decisión |
|---|---|
| 001 | El caso, no la alerta, es la unidad del producto |
| 002 | Equipo Android nativo, no WebView |
| 003 | Backend en Python con FastAPI, no en TypeScript |
| 004 | Postgres administrado como única base |
| 005 | La identidad en la ingesta es del equipo, no del usuario |
| 006 | Contrato de eventos con Pydantic como fuente |
| 007 | Telemetría a 1 Hz solo alrededor de los eventos |
| 008 | El arnés de validación se construye antes que el detector |
| 009 | Métricas públicas (PERCLOS, KSS) en vez de un puntaje propio |
| 010 | HTTPS por lotes ahora, MQTT cuando haya volumen |
| 011 | SSE desde ops-api en vez de suscripción a la base |
| 012 | El MVP se construye con simulador, sin esperar hardware |

Y las cuatro que salieron al construir el contrato de eventos en 0.3, que entran con la misma regla:

| ADR | Decisión |
|---|---|
| 013 | Taxonomía v1: 17 tipos en 6 familias, y tres contratos separados |
| 014 | El sobre del evento lleva `shift_id`, no `driver_id` |
| 015 | La licencia de un modelo se verifica en los pesos, no en el repositorio |
| 016 | Incidentes por 1.000 km monitoreados, nunca sin su cobertura |

**Criterio de salida:** los doce escritos, y la regla adoptada de que toda decisión no obvia agrega uno.

**Hecho.** Dieciséis ADR, y la regla no quedó declarada en un README: `tests/test_adr.py` comprueba la
numeración, el formato, el índice y las referencias cruzadas. La lección de 0.2 aplica también a una
convención de documentación — una regla que nada comprueba dura hasta la primera semana con prisa.

---

#### 0.5 — Hardware investigado, sin comprar

**Entrega:** un documento comparativo y una elección justificada. La compra ocurre al final de la fase 2.

Requisitos que hay que fijar antes de comparar modelos:

| Requisito | Qué hay que decidir |
|---|---|
| Longitud de onda | 940 nm es casi invisible para el conductor; 850 nm da mejor señal. Con gafas el comportamiento cambia, y esa es la prueba que decide |
| Iluminador IR | Integrado, con alcance y ángulo para la distancia real de cabina |
| Cámara | Resolución y fps mínimos para medir parpadeo, no solo para ver una cara |
| SoC | Con NPU, y con delegado disponible. De esto depende el runtime de inferencia |
| **Apertura del equipo** | Que permita instalar nuestra app con permisos de servicio en primer plano. Muchos equipos DMS son cerrados, y eso los descarta de entrada |
| Alimentación | 12 y 24 V, con apagado seguro al cortar corriente y arranque automático |
| Térmica | Rango de operación real de una cabina al sol, no el del catálogo |
| Montaje | Posición, ángulo y que no estorbe la visual |

Familias a comparar: tabletas o equipos Android industriales con cámara IR, módulos de cámara IR sobre una
placa tipo RK3588 con NPU, y equipos DMS comerciales **solo si dejan instalar software propio**.

**Criterio de salida:** una tabla comparativa con tres candidatos, una elección escrita con su motivo, y el
costo por equipo.

**Hecho:** [`HARDWARE.md`](HARDWARE.md), y la elección quedó en el ADR 017. Dos cosas salieron distintas de
lo que este plan suponía. La primera cierra una puerta: la cámara **no puede ir por USB**, porque el camino
UVC de Android está documentado para "lightweight use cases" y la configuración de ejemplo topa 1280×720 a
15 fps, así que el equipo se especifica con la cámara en el bus MIPI y no se le agrega después. La segunda
decide el SoC por una razón que no estaba en la tabla de requisitos: **Rockchip no aparece en la lista de
NPU soportadas por LiteRT**, y el runtime es lo único que no se puede cambiar sin repetir la fase 2. Y la
disyuntiva 940 nm contra 850 nm resultó falsa: el sistema de referencia del sector usa las dos.

---

#### 0.6 — Gestiones externas

**Entrega:** los trámites largos, empezados. No son código y por eso se olvidan hasta que bloquean.

- **Solicitar NTHU-DDD y DMD (Vicomtech).** Requieren formulario y aprobación, y se demoran semanas.
  Verificar si la licencia permite uso comercial, porque si no, sirven para investigar pero no para el producto.
- **Descargar MRL Eye y UTA-RLDD**, que son de acceso más directo, y dejarlos fuera del repositorio.
- **Buscar una flota o un vehículo con conductor.** Un transportador, un dueño de camión, un colectivo.
  Se necesita en la fase 6 y conseguirlo toma más de lo que uno cree.

**Criterio de salida:** solicitudes enviadas con fecha anotada, y al menos un contacto de flota abierto.

**Hecho el 3 de diciembre, la parte que no necesitaba a nadie más:** las tres verificaciones de licencias y
de hardware que estaban anotadas como pendientes. Resultado en `ESTADO.md` → "Lo que dieron las
verificaciones de 0.6", con el detalle en `DATASETS.md` §4 y `HARDWARE.md` §3. Dos consecuencias que entran
al plan: **MediaPipe no se embarca** —Google no declara la licencia de sus pesos (ADR 018), así que los
landmarks finos pasan a ser trabajo de la fase 2— y el **QCS6490 es Hexagon `v68`**, que está en la lista de
LiteRT, con lo que el ADR 017 deja de estar condicionado. Lo que falta de 0.6 son los trámites: afiliación,
las dos solicitudes, la cotización comercial y la flota.

---

**Salida de la fase 0 completa:** CI en verde con la guarda de secretos probada, el contrato de eventos
generando tipos en los tres lenguajes, los ADR escritos —dieciocho, no doce—, el hardware elegido sobre
papel y las dos gestiones externas en curso.

---

### Fase 1 — Banco de pruebas del detector · 2 a 3 semanas

La inversión de orden respecto al proyecto anterior. **El arnés antes que el detector.**

- **Arnés de reproducción**: entra un video con metadatos, sale una lista de eventos y un reporte de métricas.
  Corre en CI sobre un conjunto fijo de clips. **El lazo completo está cerrado desde el 3 de diciembre**, con
  el equipo simulado en lugar del video: `anotación → equipo → outbox → entrega → servidor → corrida → reporte`,
  en `harness/libreto.py`. Falta la punta de la izquierda, que es el detector de abajo, y el conjunto fijo de
  clips, que depende de decidir cuáles son.
- **El arnés no puede verificarse a sí mismo**, y ésta es la pieza que lo resuelve: una `Fidelidad` declara
  por construcción qué va a pasar —este episodio no se detecta, este otro llega 400 ms tarde, acá la cámara
  está tapada un minuto— y entonces el reporte tiene una respuesta conocida de antemano. Todo por índice y por
  milisegundo, nunca por probabilidad. La corrida fija `detector/tests/corridas/simulada-01/` es eso: 8
  episodios, 7 detectados, 1 duplicado, 2 falsas alarmas, 90% de cobertura y 400 ms de latencia, y el Markdown
  completo está fijado en el repositorio. La dependencia va del banco al equipo y nunca al revés (ADR 021).
- **Métricas que reporta cada corrida**: falsas alarmas por hora de conducción, latencia de detección de
  microsueño, PERCLOS contra referencia, cobertura (porcentaje de tiempo con señal confiable) y tasa de pérdida
  de rostro. **Hecho el 3 de diciembre:** `detector/swq_detector/harness/`, seis módulos y 141 pruebas, sin
  abrir un solo video. Son funciones puras sobre una anotación y un stream de eventos del contrato, así que
  corren en CI hoy. La regla de emparejamiento quedó en el ADR 019, porque decide más sobre las cifras que el
  detector mismo. La cobertura quedó partida en dos —estricta y laxa— porque con una sola la cámara tapada y
  el clip nocturno dan el mismo número (addendum del ADR 016).
- **Una corrida es una carpeta de tres archivos** (`corrida.json`, `anotacion.json`, `eventos.ndjson`) y se
  mide con `python -m swq_detector.harness evaluar <carpeta>`. Los eventos se leen con el `parse` del
  contrato, el mismo de la ingesta, y un tipo desconocido detiene la carga en vez de medir con una parte del
  stream ciega. **Hecho el 3 de diciembre.**
- **Acuerdo entre etiquetadores** (`harness/acuerdo.py`): dos etiquetados del mismo clip, emparejados por
  solape temporal, dan Jaccard, desfase de inicio con signo y la tolerancia sugerida para el ADR 019. **La
  cuenta está hecha; el número no**, porque necesita los clips doblemente etiquetados del punto de abajo.
  Hasta entonces cada reporte avisa que la tolerancia que usó está sin medir.
- **El simulador hostil** (`simulator/swq_simulator/`): el equipo falso que le da streams al arnés y, en la
  fase 2, a la ingesta. **Hecho el 3 de diciembre**, 95 pruebas. Reloj de pared que miente mientras el
  monótono se mantiene, outbox acotado con la política de descarte del ADR 020, transporte que pierde,
  corta la respuesta después de entregar, acepta medio lote y desordena, y un tipo de evento que el
  servidor no conoce. Todo determinista por semilla: una corrida que falla se vuelve a correr igual.
- **Línea base geométrica en Python**: EAR, MAR y pose sobre MediaPipe, pero ya calculando PERCLOS y microsueño
  con las definiciones de `ARQUITECTURA.md` §1, no el puntaje inventado del sistema anterior. MediaPipe sirve
  acá y no en el equipo: el ADR 018 lo admite como herramienta de medición en banco, porque eso no se
  distribuye, y lo prohíbe en el producto. Lo que se embarca sale de la fase 2.
- **Datos**: MRL Eye y UTA-RLDD descargados; NTHU-DDD y DMD cuando aprueben; más grabaciones propias con webcam
  y en carro, incluyendo de noche, con gafas y con la cámara mal puesta a propósito.
- **Protocolo de grabación propia escrito** (`docs/GRABACION.md`). **Hecho el 5 de diciembre.** Seis clips de
  webcam con su guion, el frame rate constante como requisito —con frame rate variable la conversión de
  milisegundos a cuadros miente, y miente más cuanto más avanza el clip—, 30 fps como piso porque por debajo
  un parpadeo son dos cuadros, y la planilla KSS para el único caso en que un clip propio puede traer
  somnolencia de referencia: grabarse de verdad cansado y responderla durante la grabación. Lo que estos
  clips **no** pueden sostener es una tasa de somnolencia: un cierre actuado es un cierre, un nivel actuado
  no es nada.
- **Criterio de etiquetado escrito** (`docs/ETIQUETADO.md`): qué es un cierre y dónde empieza, qué no se
  marca, el formato de la hoja de marcas, los casos difíciles resueltos de antemano y el protocolo de doble
  etiquetado. **Hecho el 3 de diciembre.** La decisión de fondo es el ADR 022: el etiquetador marca tramos
  de lo que vio —cierres, miradas, conducción— y los episodios, el PERCLOS y el denominador se derivan por
  regla, con los umbrales escritos en la hoja. La somnolencia no se deriva de nada: entra sólo con una
  fuente externa declarada, y el convertidor se niega sin ella. `harness/etiquetado.py` convierte la hoja
  en la anotación con `python -m swq_detector.harness etiquetar`.
- **Falta la parte etiquetada dos veces**, que es lo que mide el acuerdo entre etiquetadores y lo único que
  puede fijar la tolerancia del ADR 019. Está bloqueado por dos cosas de afuera: los clips y el segundo
  etiquetador.

**Salida:** una frase con números reales. *"La línea base tiene X falsas alarmas por hora, detecta microsueños
de 1 segundo en Y milisegundos y cubre el Z% del tiempo."* A partir de ahí, cada cambio del detector se compara
contra ese número en minutos, no probándolo en una carretera.

---

### Fase 2 — Plataforma y simulador · 2 a 3 semanas

- **Esquema de datos completo** con migraciones Alembic: equipos, vehículos, conductores, turnos, viajes,
  telemetría particionada, eventos, tipos de evento, eventos desconocidos, casos, bitácora del caso, salud
  de equipo y outbox. **Hecho el 4 de diciembre:** catorce tablas en `platform/swq_platform/db/`, dos
  migraciones y 54 pruebas contra un Postgres de verdad, no contra un sustituto. El sobre del evento va en
  columnas con sus restricciones, el payload entero en `jsonb`, y las cinco cifras que la consola filtra en
  columnas generadas que no se pueden escribir (ADR 023). `events` no está particionada a propósito: en
  Postgres, particionar por fecha y tener `event_id` único son incompatibles, y la idempotencia no es
  negociable. Los grants por columna y los triggers de append-only quedaron acá y no en la ingesta, con su
  propia prueba de totalidad (ADR 024).
  La lista de `kind` de `ARQUITECTURA.md` §6 quedó vieja —es anterior al ADR 013 y todavía nombra
  `microsleep`, `yawn`, `head_nod` y `phone_use`—, así que el esquema sigue al contrato y no a ese párrafo.
  `telemetry_samples` se crea particionada y vacía: en el contrato v1 nadie la produce todavía, y el
  denominador de kilómetros sale de `odometer_sample`.
- **ingest-api** sobre el `shared/` rescatado del backend de Arriero: factory de app, middleware de request id,
  manejadores de error, configuración perezosa.
- Identidad de equipo con credencial propia y token corto. Se va para siempre la llave pública compartida.
- Ingesta **idempotente** por la llave del evento, con detección de huecos en la secuencia del equipo.
- **Simulador de equipo**: cliente que reproduce un clip del arnés, genera eventos reales del contrato, mantiene
  su outbox local y los sube. Con modo "sin señal" y modo "reloj desfasado".

**Salida:** prueba de modo avión. El simulador corre 30 minutos sin red y al reconectar no se pierde ni un evento
ni se duplica ninguno. Esa prueba vive en CI.

---

### Fase 3 — Casos · ~2 semanas

Aquí el proyecto deja de ser un detector y se vuelve un producto.

- Worker (ARQ o Celery) leyendo del outbox de la base.
- **Regla de agrupación**: eventos del mismo turno dentro de una ventana se juntan en un caso, y la severidad
  escala con cantidad y tipo. Configurable, porque es la regla que decide si la consola es usable.
- Máquina de estados del caso: abierto, asignado, con acuse, resuelto, cerrado. Con SLA que corre.
- Auditoría append-only: quién hizo qué y cuándo.
- Agregados: eventos por cada 1.000 km, tiempo de respuesta, tasa de confirmación.

**Salida:** cuarenta eventos de un conductor cansado producen **un** caso, no cuarenta alertas.
Y un caso no se puede cerrar sin motivo, ni quedar asignado a dos personas.

---

### Fase 4 — Consola · 2 a 3 semanas

- Next.js con la **cola de casos abiertos como pantalla principal**, ordenada por severidad y SLA.
- Tiempo real por SSE desde ops-api.
- Acciones: tomar, llamar, cerrar con motivo.
- Detalle del caso con el mapa **adentro**, como contexto, nunca como pantalla de inicio.
- Vista de conductor con tendencia, y vista de salud de flota.
- Autenticación de usuarios delegada al Postgres administrado; `shared/auth.py` ya valida esos tokens.

**Salida:** alguien que nunca vio la consola cierra un caso correctamente sin que le expliquen.
Y con esto **el producto está completo de punta a punta**, alimentado por el simulador.

---

### Fase 5 — Equipo Android · 3 a 4 semanas

Empieza en un teléfono de desarrollo cualquiera. La arquitectura no cambia cuando llegue el equipo fijo.

- Foreground service dueño del ciclo de vida, con WakeLock y exclusión de optimización de batería.
- CameraX con ImageAnalysis a frecuencia fija.
- Outbox en SQLite (Room) en modo WAL, el mismo comportamiento que ya probó el simulador.
- LiteRT con delegado de GPU, con la línea base de la fase 1 portada a Kotlin.
- Manejo de ausencia de rostro y cámara tapada como eventos, no como silencio.
- Pito escalonado con confirmación, con gating por velocidad, y la latencia de confirmación guardada en el evento.

**Salida: prueba de paridad.** El mismo video procesado por el arnés en Python y por la app en Kotlin produce
los mismos eventos dentro de una tolerancia definida. Más ocho horas corriendo sin que el sistema operativo
mate el servicio.

> Nota técnica: la lógica de detección va a existir dos veces, en Python y en Kotlin, y van a divergir.
> La prueba de paridad lo detecta. Si la divergencia se vuelve dolorosa, la salida es mover el núcleo a Rust
> y compilarlo para ambos. Es una decisión que se toma **cuando duela**, no ahora: hoy agregaría un lenguaje
> al camino crítico.

---

### Fase 6 — Hardware real e infrarrojo · 3 a 4 semanas

- Equipo fijo con cámara IR, montaje en cabina, alimentación del vehículo, comportamiento ante corte de energía.
- **Regrabación del conjunto de oro con el hardware real**, de noche y con gafas. El arnés vuelve a correr y
  casi seguro los números empeoran: ese es el punto de haberlo construido antes.
- Cabeza de estado de ojo entrenada con MRL Eye más el dato propio en IR.
- Red de pose de cabeza para ángulos grandes.
- Ajuste y versionado de umbrales, desplegables de forma remota.

**Salida:** métricas en IR nocturno dentro del rango definido, medidas con el mismo arnés de la fase 1.

---

### Fase 7 — Piloto · 3 a 4 semanas de operación

- Dos vehículos reales, con conductores reales y un despachador real.
- Se miden falsas alarmas por hora y por equipo, tiempo de respuesta por caso, cobertura, tasa de confirmación.

**Salida, que es la prueba de verdad del MVP:** la tasa de falsas alarmas está por debajo del umbral acordado
y **el despachador sigue usando la consola voluntariamente el día 10**. Si la abandona, el producto no sirve
todavía, por buenas que sean las métricas del detector.

---

### Después del MVP

Modelo temporal sobre ventanas de 30 a 60 s, indicadores normalizados completos, adaptadores para cámaras DMS
comerciales sobre el mismo contrato de eventos, y la decisión del clip de evidencia bajo petición.

---

## 3. Paralelización

El contrato de eventos de la fase 0 existe precisamente para esto. Apenas entre una segunda persona:

| Carril | Fases | Depende de |
|---|---|---|
| **Detección** | 1, 5, 6 | Contrato de eventos |
| **Plataforma** | 2, 3 | Contrato de eventos |
| **Consola** | 4 | Fase 3 |

Con dos personas, los carriles de detección y plataforma corren en paralelo desde el final de la fase 0 y se
encuentran en la fase 5. Con una persona el orden es el de §2, y vale la pena respetarlo: la fase 1 antes que
la 2 porque es la que más riesgo elimina.

---

## 4. Estructura del repositorio

```
SWQ/
├─ contracts/        Contrato de eventos. Fuente única, genera tipos Python y TS
├─ detector/
│  ├─ core/          Features y reglas. Es lo que se porta a Kotlin
│  ├─ harness/       Arnés de reproducción y métricas
│  └─ training/      Entrenamiento de las cabezas IR
├─ platform/
│  ├─ shared/        Rescatado del backend de Arriero
│  ├─ ingest_api/    Ingesta: equipos escriben
│  ├─ ops_api/       Operación: consola lee
│  ├─ worker/        Agrupación en casos, SLA, agregados
│  └─ migrations/
├─ simulator/        Equipo falso que reproduce clips reales
├─ console/          Next.js
├─ device/           Android, Kotlin
└─ docs/             ADRs, CONTEXTO.md, ARQUITECTURA.md, ESTADO.md
```

---

## 5. Ritmo de trabajo

Sobre la petición de avanzar lo máximo por sesión sin bajar calidad, estas son las reglas que lo hacen posible.
No son burocracia: son lo que permite que una sesión arranque rápido en vez de releer todo.

- **Ninguna sesión termina con algo a medias en la rama principal.** Si no se alcanzó a cerrar, queda en una rama.
- **CI verde siempre.** El arnés de la fase 1 corre en cada cambio que toque detección; las pruebas con
  testcontainers en cada cambio que toque la plataforma.
- **`docs/ESTADO.md` se actualiza al final de cada sesión**: qué quedó hecho, qué decisión se tomó y cuál es la
  siguiente tarea concreta. Es lo que hoy hace `CONTEXTO.md`, y es la razón por la que esta sesión pudo arrancar
  sin haber visto nada.
- **Una decisión no obvia, un ADR.** Corto: contexto, opciones, decisión, consecuencia.
- **Cambios pequeños con prueba.** El bug de tipos que perdía los eventos de "posible fatiga" en el sistema
  anterior era invisible en revisión y obvio en una prueba de integración.

---

## 6. Riesgos ordenados por lo que pueden costar

| Riesgo | Señal temprana | Mitigación |
|---|---|---|
| El detector en IR nocturno es peor de lo esperado | Métricas de la fase 6 contra las de la fase 1 | El arnés existe desde la fase 1; el SDK comercial queda evaluado como salida |
| Falsas alarmas tan altas que el conductor ignora el pito | Tasa por hora en el piloto | Es la métrica principal del arnés desde el primer día |
| El despachador abandona la consola | Uso al día 10 del piloto | La regla de agrupación y el cierre con motivo; la cola, no el mapa |
| No conseguir flota para el piloto | Fase 0 sin avance en esa gestión | Empezar la gestión hoy, no en la fase 6 |
| Divergencia entre el detector Python y el Kotlin | Prueba de paridad de la fase 5 | Si duele, núcleo en Rust |
| Dataset público no aprobado o sin licencia comercial | Respuesta del trámite | El conjunto de oro propio es el que manda; los públicos son complemento |

---

## 7. La primera tarea

Fase 0: crear el monorepo con la estructura de §4, el CI y el contrato de eventos v1.
Es trabajo que no depende de nada externo y desbloquea los dos carriles.
