# Contexto del proyecto: software de seguridad vial para flotas

Este archivo resume todo lo conversado hasta el 25 de noviembre de 2026 para que una sesión nueva de Claude Code pueda arrancar sin haber visto nada antes. Idioma de trabajo: español. Zona horaria: America/Bogota.

## 1. De dónde venimos

Tomando (GitHub `thomaszambrano`) trabajó con amigos en un proyecto bajo la organización de GitHub `Zolutio-org`. Era un software que detectaba fatiga del conductor en camiones y buses: el celular pitaba cuando detectaba somnolencia y un CRM mostraba la posición de los conductores en tiempo real. El proyecto murió.

En `Zolutio-org` solo se ven dos repositorios: un deck de presentación para SURA y el CRM compilado (sin código fuente). El código real está en esta carpeta local, `App Iglu` (en el Mac: `/Users/thomasosorio/Documents/App Iglu`). Casi todo el código fuente está "solo en iCloud", así que puede requerir descargarlo antes de leerlo.

## 2. Qué queremos hacer

Crear un software nuevo, desde cero, de seguridad vial para flotas de transporte. No se trata de copiar el anterior sino de ir más directo al problema. Un posible destinatario eventual es Rapido Ochoa, empresa de transporte regional en Colombia, pero no es el tema de trabajo ahora.

Por ahora no hay nada comercial ni de precios: el foco es solo el software.

## 3. Decisión de hardware

- Se usará un **equipo Android fijo en cabina con cámara infrarroja**, alimentado por el vehículo.
- Se descartó usar el celular del conductor.
- Las cámaras DMS comerciales (por ejemplo Streamax o Teltonika) entran después, mediante adaptadores sobre un formato común de eventos. No son la base porque entregan etiquetas ya decididas por un firmware cerrado, no la señal cruda.

## 4. Análisis de producto

El problema de fondo del proyecto anterior era que **la alerta terminaba en una pantalla sin dueño**. El software nuevo gira alrededor del **caso**: algo que una persona atiende y cierra, con el tiempo de respuesta medido.

**Lo que se queda**
- Detección en el dispositivo, sin subir video.
- Pito en cabina.
- Los cuatro eventos base (ojos cerrados o microsueño, bostezo, cabeceo, distracción o mirada fuera de la vía).
- La posición como contexto del evento.

**Lo que mejora**
- Pito escalonado, con confirmación del conductor.
- Nivel de alerta por conductor, cruzado con velocidad, hora del día y horas al volante.
- Eventos en tiempo real por un canal seguro.
- Casos en vez de alertas sueltas.
- Indicadores normalizados, como eventos por cada 1.000 km, en vez de conteos brutos.

**Lo que se va**
- El CRM como superficie principal; se reemplaza por una **consola de despacho**.
- El mapa en vivo como pantalla central.
- Guardar solo resúmenes diarios.

## 5. Señales que faltaban en el sistema anterior

- Velocidad del vehículo.
- Horas continuas al volante.
- Quién está manejando.
- Cámara tapada o rostro no visible.
- Si el conductor reaccionó a la alerta.
- Kilómetros recorridos.
- Salud del equipo (cámara, GPS, conectividad, batería).
- Qué se hizo con cada caso.

## 6. Hallazgos de la revisión del código anterior (24 nov 2026)

Revisión de solo lectura. Las rutas son relativas a la raíz de `App Iglu`.

### Organización de la carpeta
- `src/`: app "Iglu" en React 19 + Vite + TypeScript, empaquetada para Android con Capacitor 8 (una WebView). De ahí salen dos apps: conductor (`dist-driver/`, `src/main.tsx`) y panel admin web (`dist-admin/`, `src/admin.tsx`). Ver `README.md`.
- `supabase/migrations/`: tablas `truck_positions`, `drowsiness_events`, `drivers`, rutas y paradas.
- `truck-crm/CRM/`: CRM aparte, "FleetGuard Dashboard", en React 18 + Leaflet (JSX).
- `arriero-backend.tar.gz`: backend nuevo en Python/FastAPI con dos servicios (`backend/ingest_api` y `backend/ops_api`), de julio y agosto de 2026 (Thomas Osorio Zambrano y Miguel Ángel Riveros).
- `detector-de-cansancio-y-somnolencia-facial.zip`: prototipo hecho en Google AI Studio.
- También hay `docs/`, `documents/` (diseño y arquitectura del backend), `.qwen/skills/`, `coverage/` y builds compilados.

### Cómo funciona la detección
- Modelo: **MediaPipe Face Landmarker** (478 puntos más blendshapes), corriendo local en la WebView, con el modelo servido desde `public/mediapipe/`. No hay modelo propio ni entrenamiento: son **reglas heurísticas** sobre los puntos.
- Lógica principal: `src/services/drowsinessAnalyzer.ts`, con apoyo de `src/services/drowsiness/constants.ts`, `adaptiveBaseline.ts` y `faceReliability.ts`, y de `src/utils/landmarkUtils.ts`.
- Señales: EAR (ojos), MAR (boca), pose de cabeza desde la matriz de transformación de MediaPipe, quietud facial y conteo de parpadeos. Si hay blendshapes (`eyeBlink > 0.5`, `jawOpen > 0.5`), tienen prioridad sobre el EAR geométrico.
- Decisión: cada señal suma puntos por segundo a un puntaje de 0 a 100 que decae 10 puntos por segundo. Con 38 pasa a "posible fatiga" y con 70 a "somnolencia". La alarma suena con puntaje mayor o igual a 70, o con ojos cerrados durante 1,35 veces el umbral de duración.
- Defaults en `src/types/settings.types.ts`: detección adaptativa **apagada**, sensibilidad **baja**, duración de cierre de ojos **2,5 s**. En la práctica, la alarma llega hacia los **3 a 4 segundos de ojos cerrados** (unos 100 m a 90 km/h). Los microsueños de 1 a 2 s no disparan nada. El prototipo del zip usaba 1,2 s.

### Problemas concretos encontrados
- **Silencio sin rostro:** si no se detecta la cara (por ejemplo, la cabeza cayó), el estado pasa a `no-face`, el puntaje se congela y no hay alerta.
- **Falso positivo de parpadeo:** "Parpadeo repetido" se activa con 5 parpadeos en 20 s, que es una frecuencia normal. La existencia de `.qwen/skills/mobile-fatigue-false-positive-adjustment` sugiere que el equipo ya peleaba con falsas alarmas.
- **Bucle frágil:** el análisis corre en `requestAnimationFrame` (`src/hooks/useDrowsinessDetection.ts`), que se pausa si la pantalla se apaga o la app pasa a segundo plano.
- **Alarma:** suena en bucle hasta que el conductor toca la pantalla (`src/hooks/useAudioAlert.ts`) y suena aunque el vehículo esté parado; solo la voz mira la velocidad (`src/hooks/useDrowsinessVoiceCoaching.ts`). El sonido es `sounds/alarma-de-auron-play.mp3`, un meme de un streamer.
- **Sin validación:** `docs/drowsiness-detection.md` reconoce que nunca se validó contra datasets de somnolencia.

### Comunicación con el CRM y el backend
- La app escribe **directo a Supabase** con la anon key: cada 3 s un upsert de GPS y estado en `truck_positions`, y un insert en `drowsiness_events` en cada cambio de estado (`src/hooks/useTruckBroadcast.ts`, `src/services/fleetService.ts`). El CRM lee por Supabase Realtime.
- **Bug de tipos que perdía eventos:** en `src/App.tsx` el estado de detección se convierte con `as DrowsinessStatus`. El estado `possible-fatigue` no está permitido en la tabla (`supabase/migrations/20260612200902_create_drowsiness_events.sql` solo acepta `drowsy`, entre otros), así que esos inserts fallan y solo quedan en `console.error`.
- **Sin cola sin conexión:** si falla el envío, el evento se pierde.
- **Política de Supabase que probablemente nunca se aplicó:** `supabase/migrations/20260612200753_harden_truck_positions_rls.sql` compara `id` (uuid) con `auth.uid()::text` y usa columnas `"speedKph"`, `"accuracyM"` y `"headingDeg"` que no existen (las reales son `speed_kph`, etc.). Lo más probable es que fallara y quedara la política original de `20260606000514_create_truck_positions.sql` con `using (true)`, que deja escribir la posición de cualquier camión con la anon key. El backend nuevo lo reconoce en un comentario de `backend/sql/001_schema.sql`.
- **CRM:** no tiene forma de atender, asignar ni cerrar una alerta. El feed del admin muestra los últimos 20 eventos. Los contadores de "fuma", "celular" y "velocidad" vienen de datos mock en `truck-crm/CRM/src/data/localDrivers.js`, porque el detector nunca los produce. Depende del servidor demo público de OSRM y de avatares de pravatar.
- **Backend FastAPI (lo mejor hecho):** dentro de `arriero-backend.tar.gz`, carpeta `arriero-backend-supabase/backend/`. Separa la ingesta (`ingest_api`: posiciones y eventos) de la operación (`ops_api`: conductores, rutas, alertas). Tiene roles de Postgres (`sql/002_roles.sql`), RLS, tests con testcontainers y una tabla `alerts` con severidad. Pero la app aún no lo usaba, y está metido dentro de un fork completo del monorepo de Supabase (unos 41 MB).

### Qué rescatar como referencia
- El puntaje con decaimiento en el tiempo.
- El descarte de cuadros con saltos bruscos y el suavizado EMA.
- El modo perfil que usa el ojo visible.
- La línea base adaptativa por conductor.
- Los tests del analizador (`src/services/__tests__/`, `src/services/drowsiness/__tests__/`).
- El diseño de dos servicios con roles del backend FastAPI.

### Qué descartar
- La WebView con `requestAnimationFrame` como motor de detección; en el Android fijo debe ser nativo, con servicio en primer plano.
- Los umbrales por defecto.
- Que el dispositivo escriba directo a la base de datos.
- El CRM con datos mock.
- El sonido de alarma.
- El fork completo de Supabase.

### Contraste con el análisis previo
- **Confirma:** la alerta terminaba en una lista sin dueño ni acuse, y la detección sí ocurría en el dispositivo sin subir video (`docs/privacy.md`).
- **Matiza:** no había un "modelo de fatiga", sino reglas sobre MediaPipe. El pito no escalaba (un solo sonido en bucle; solo la voz tenía dos niveles). Además del problema de producto, había pérdida de datos y huecos de seguridad en la tubería de envío.

## 7. Estado actual y siguiente paso

- No se ha escrito código del software nuevo.
- **24 nov 2026:** se re-evaluó la arquitectura completa por capas en `ARQUITECTURA.md` (detección, datos en el equipo, transporte, backend, modelo de datos, consola, operación, con una decisión y su motivo por capa), y se definió el plan de construcción por fases hasta el MVP en `PLAN.md`.
- Decisiones nuevas de esa sesión: backend en FastAPI y no en TypeScript, porque el detector es Python de todas formas; Postgres administrado como única base, porque el caso necesita transacciones; telemetría a 1 Hz solo alrededor de los eventos; y **el arnés de validación se construye antes que el detector**.
- Siguiente paso: **fase 0 del plan**, o sea el monorepo con CI y el contrato de eventos v1. No depende de hardware ni de vehículo.
- Dos gestiones externas arrancan ya porque tardan: solicitar los datasets NTHU-DDD y DMD, y conseguir una flota para el piloto.

## 8. Aviso de seguridad

En la carpeta `App Iglu` hay archivos `.env` (raíz, `truck-crm/.env`, `truck-crm/.env.local`, `truck-crm/CRM/.env`) y una llave privada `arriero-dev-key.pem`. **No deben subirse a ningún repositorio.** El `.gitignore` de la raíz los excluye, pero conviene revisarlo en cualquier repo nuevo. No se abrieron durante la revisión.
