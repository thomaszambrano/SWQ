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
> con un motivo, y al final de la semana hay un número de eventos por cada 1.000 km por conductor.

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

### Fase 0 — Cimientos · ~1 semana

Nada de esto es glamoroso y todo se paga solo.

- Monorepo con la estructura de §4, CI desde el primer commit, linters, formateo, hooks de pre-commit.
- **Escáner de secretos en CI.** El proyecto anterior terminó con cuatro `.env` y un `.pem` en la carpeta.
- Registro de decisiones (ADR). Las ya tomadas en `ARQUITECTURA.md` entran como ADR 1 a 10, para que dentro
  de seis meses se sepa por qué, y no solo qué.
- **Contrato de eventos v1**: el esquema del evento de detección, versionado, con la llave de idempotencia.
  Es la pieza que desacopla todo lo demás, y por eso va primero.
- Elección de hardware investigada y escrita (SoC, cámara, montaje, alimentación), sin comprar aún.
- Solicitudes de datasets enviadas.

**Salida:** CI verde en un repositorio vacío pero vivo, contrato de eventos publicado y generando tipos
para Python y TypeScript, y las dos gestiones externas en curso.

---

### Fase 1 — Banco de pruebas del detector · 2 a 3 semanas

La inversión de orden respecto al proyecto anterior. **El arnés antes que el detector.**

- **Arnés de reproducción**: entra un video con metadatos, sale una lista de eventos y un reporte de métricas.
  Corre en CI sobre un conjunto fijo de clips.
- **Métricas que reporta cada corrida**: falsas alarmas por hora de conducción, latencia de detección de
  microsueño, PERCLOS contra referencia, cobertura (porcentaje de tiempo con señal confiable) y tasa de pérdida
  de rostro.
- **Línea base geométrica en Python**: EAR, MAR y pose sobre MediaPipe, pero ya calculando PERCLOS y microsueño
  con las definiciones de `ARQUITECTURA.md` §1, no el puntaje inventado del sistema anterior.
- **Datos**: MRL Eye y UTA-RLDD descargados; NTHU-DDD y DMD cuando aprueben; más grabaciones propias con webcam
  y en carro, incluyendo de noche, con gafas y con la cámara mal puesta a propósito.
- Criterio de etiquetado escrito, y una parte etiquetada dos veces para medir el acuerdo entre etiquetadores.

**Salida:** una frase con números reales. *"La línea base tiene X falsas alarmas por hora, detecta microsueños
de 1 segundo en Y milisegundos y cubre el Z% del tiempo."* A partir de ahí, cada cambio del detector se compara
contra ese número en minutos, no probándolo en una carretera.

---

### Fase 2 — Plataforma y simulador · 2 a 3 semanas

- Esquema de datos completo (`ARQUITECTURA.md` §6) con migraciones Alembic: dispositivos, vehículos, conductores,
  turnos, viajes, telemetría particionada, eventos, casos, auditoría, salud.
- **ingest-api** sobre el `shared/` rescatado del backend de Arriero: factory de app, middleware de request id,
  manejadores de error, configuración perezosa, roles de Postgres con grants por columna.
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
