# Estado

Se actualiza al final de cada sesión de trabajo. Quien llegue nuevo lee esto primero.

---

## Última actualización: 3 de diciembre de 2026

### Dónde vamos

**Fase 0 del plan** (cimientos). No hay código de producto todavía. La taxonomía de eventos ya está
decidida, así que 0.3 está lista para escribirse.

### Hecho el 3 de diciembre

- `docs/DATASETS.md`: inventario de datasets con licencias **verificadas en la fuente**, los borradores
  de solicitud a NTHU-DDD y DMD, y una sección nueva sobre licencias de pesos preentrenados.
- Búsqueda de datasets de uso libre para entrenar. Resultado: **no existe ninguno limpio**. Ver abajo.
- **Taxonomía v1 decidida:** 17 tipos en 6 familias, con señales, eventos y casos separados como tres
  contratos. Queda escrita en `PLAN.md` §2, subfase 0.3.
- La definición del MVP pasó a **incidentes por 1.000 km monitoreados**, con su cobertura.

### El hallazgo de licencias, que cambió el plan de ML

Se buscaron datasets de somnolencia de uso libre en Hugging Face, Kaggle, Roboflow, Zenodo, IEEE
DataPort y GitHub. **Ninguna fuente pública está limpia para entrenar los pesos de un producto
comercial.** Todo cae en dos cubetas:

| Cubeta | Ejemplos | Problema |
|---|---|---|
| Procedencia clara, licencia restrictiva | DROZY, CEW, RT-BENE, UL-DD | Dicen explícitamente que no |
| Etiqueta permisiva, procedencia turbia | Roboflow Universe, espejos de Kaggle | Un CC BY 4.0 de quien no es dueño de las imágenes no otorga nada |

La segunda es la peligrosa porque *parece* resuelta. En Roboflow el CC BY 4.0 es **el valor por defecto
cuando quien sube no especifica licencia**, su plan público limita el uso a "internal, non-commercial
use", y Roboflow no representa nada sobre la procedencia.

**Lo que cambia:** el problema no son los datos, son los pesos. La etapa que necesita millones de
imágenes —cara y landmarks— no la entrenamos nosotros, viene de un modelo preentrenado. Ahí hay que
verificar la licencia **de los pesos**, no del repositorio: InsightFace tiene código MIT que dice
"no limitation for both academic and commercial usage" y pesos "for non-commercial research purposes
only", en el mismo repositorio. YuNet (OpenCV Zoo) sí es MIT en código y pesos.

Esto valida el diseño de tres etapas por una razón no prevista: **confina el problema de licencias a la
etapa 1**, donde un modelo permisivo lo resuelve. La etapa 2 necesita miles de recortes, no millones, y
esos los grabamos nosotros — como ya exigía la restricción técnica de usar la cámara IR definitiva.

### Hecho el 24 de noviembre

- Re-evaluación completa de la arquitectura por capas → `docs/ARQUITECTURA.md`.
- Plan de construcción por fases hasta el MVP → `docs/PLAN.md`.
- Repositorio inicializado y conectado a `thomaszambrano/SWQ` (privado).
- `.gitignore` con exclusión de secretos, datasets y modelos.
- Se incorporó `docs/PLAN_ML_DETECCION.md`, que detalla la parte de ML del detector.
- Subfases 0.1 y 0.2 ejecutadas: estructura del monorepo, workspace de uv, ruff, mypy estricto,
  pytest, pre-commit y CI en GitHub Actions.

### Corrección de 0.2: la guarda de secretos estaba declarada, no probada

0.2 se había marcado como hecha sin cumplir su criterio de salida. Tres huecos reales:

| Hueco | Por qué importaba |
|---|---|
| pre-commit sólo tenía `detect-private-key` | Busca bloques PEM. Un PAT de GitHub le pasa por el lado, y un PAT es lo que ya se filtró una vez en este proyecto |
| CI sólo corría en los push a `main` | Una rama de trabajo no se revisaba hasta abrir el pull request, que es cuando ya hay historial que reescribir |
| No había prueba de que un PAT fuera rechazado | El criterio de salida de 0.2 dice literalmente que si no se prueba que la guarda funciona, no existe |

Cómo quedó: gitleaks es el primer hook de pre-commit y corre en los dos jobs de CI, con una sola
versión que una prueba verifica contra el workflow. CI corre en los push de todas las ramas.
`scripts/verificar_gitleaks.py` arma un PAT de grano fino **sintético en tiempo de ejecución** y
comprueba detección, especificidad de la regla y control negativo.

Lo que se verificó de verdad, no por declaración:

- Un commit real en un clon desechable, con un error de lint y un PAT sintético: hook de secretos y
  ruff en `Failed`, `git commit` con código 1, **ningún commit creado**.
- La prueba sabe ponerse roja: apuntada a un escáner falso que nunca encuentra nada, falla.
- En CI: `10 passed`, sin ningún skip. La prueba **falla en vez de saltarse** cuando la variable `CI`
  está puesta, porque un skip y un pase se ven casi iguales en un log verde.

La lección, que aplica al resto del plan: una guarda configurada y una guarda probada no son lo mismo,
y el único criterio de salida que vale es el que falla cuando debe fallar.

### Matiz entre `PLAN.md` y `PLAN_ML_DETECCION.md`

Los dos dicen cosas distintas sobre grabar sin la cámara IR definitiva, y los dos tienen razón en su ámbito:

- **Para construir el arnés y la línea base**, sirve cualquier video: webcam, celular, carro particular.
  El arnés es infraestructura de software y no depende de la cámara.
- **Para entrenar y validar las cabezas IR**, no sirve: el dato de entrenamiento tiene que venir de la misma
  cámara que verá en producción. Ese es el conjunto de oro de verdad y exige el hardware definitivo.

O sea: se empieza hoy sin hardware, pero ningún número medido con webcam se puede presentar como resultado
en IR, y el conjunto de oro se regraba cuando llegue el equipo.

### Decisiones tomadas

| Decisión | Motivo corto |
|---|---|
| Backend en FastAPI, no en TypeScript | El detector es Python de todas formas; escribir el contrato dos veces es donde se cuelan los bugs |
| Next.js solo para la consola | Es frontend, no backend |
| Postgres administrado como única base | El caso es una máquina de estados: necesita transacciones y restricciones |
| Telemetría a 1 Hz solo alrededor de los eventos | 1,4 millones de filas al día en vez de 7,2 |
| El arnés de validación se construye antes que el detector | El proyecto anterior nunca se midió contra nada |
| El MVP se construye sin hardware, con un simulador de equipo | No hay cámara IR ni cabina todavía, y esperar no aporta |
| Los tipos de Kotlin se generan y **se compilan ya**, en un módulo JVM puro | Sin un Gradle que los compile, "el contrato es igual en tres lenguajes" sería una intención, no un hecho verificado. Sin SDK de Android: la app después sólo lo consume |
| El conductor **se identifica en el equipo al iniciar turno** | Atribución auditable sin reconocimiento facial, que metería el MVP de lleno en dato biométrico sensible. Corrección manual desde la consola cuando alguien olvide marcar turno |
| Métrica principal: incidentes por **1.000 km monitoreados**, nunca sin su cobertura | Normalizar sobre el kilometraje total premiaría al vehículo con la cámara tapada |
| Los datasets públicos sirven para **medir**, no para entrenar lo que se vende | Verificado leyendo las licencias: ninguna fuente pública está limpia para entrenar un producto comercial. Ver `DATASETS.md` §3 |
| La licencia de un peso preentrenado se verifica **en los pesos**, no en el repositorio | InsightFace: código MIT sin limitación comercial declarada, pesos restringidos a investigación no comercial, en el mismo repo. Es el patrón por defecto, no la excepción |
| **Taxonomía v1: 17 tipos en 6 familias**, con señales, eventos y casos como tres contratos separados | Mezclarlos duplica la máquina de estados del caso en dos lugares. Y el equipo no puede emitir `device_offline`: si está desconectado, no manda nada |
| Sin tipo `microsleep`; la observabilidad es **una sola transición**; bostezo y cabeceo son señales | Una cámara observa cierre de párpado, no un microsueño. Tres eventos para el mismo instante inflan el conteo sin agregar información |
| El sobre lleva `shift_id`, **no `driver_id`** | El equipo no debería afirmar identidad en cada evento. Un turno mal marcado se corrige con un `UPDATE` en vez de reescribir el histórico, y el dato personal queda en una tabla en vez de en millones de filas |

### Siguiente tarea

Terminar la fase 0, que quedó desglosada en subfases en `PLAN.md` §2:

| Subfase | Estado |
|---|---|
| 0.1 Repositorio y estructura | **Hecho** |
| 0.2 Herramientas y CI | **Hecho y verificado** (el toolchain de TypeScript se pospuso a 0.3) |
| 0.3 **Contrato de eventos v1** | En curso. Taxonomía decidida; falta escribir el código |
| 0.4 Los doce ADR de las decisiones ya tomadas | Pendiente |
| 0.5 Hardware investigado, sin comprar | Pendiente |
| 0.6 Gestiones externas (datasets, flota) | Pendiente |

Lo inmediato: escribir el contrato de 0.3. La taxonomía ya está fijada en `PLAN.md` §2, subfase 0.3:
modelos de Pydantic v2 como fuente, JSON Schema exportado, tipos de TypeScript y Kotlin generados,
corpus de oro de ejemplos válidos e inválidos, y pruebas de conformidad en los tres lenguajes.

### Cómo se trabaja en este repositorio

```
uvx pre-commit install        # una vez: engancha el hook de git
uvx pre-commit install-hooks  # una vez: compila gitleaks (necesita Go)
uv sync --all-packages        # entorno de Python
uv run pytest                 # pruebas
uv run ruff check . && uv run mypy
```

Sin `install-hooks`, la prueba de la guarda de secretos se salta en local, avisando. En CI no se salta
nunca: ahí falla.

Python se fija en 3.13 con `.python-version`, y uv lo descarga solo. mypy corre en **estricto** desde el
primer día: activarlo después nunca pasa, porque cuando ya hay código el costo de ponerlo en verde hace que
se posponga para siempre.

### Bloqueos y gestiones externas en curso

- [ ] **Decidir con qué afiliación se piden NTHU-DDD y DMD.** Los borradores están listos en
      `DATASETS.md` §7 y §8; no puedo enviar correo, firmar una licencia ni declarar una afiliación.
- [ ] Verificar la licencia de los pesos de MediaPipe en su model card, y la procedencia de YuNet
      (bloquea la fase 2, no la 0).
- [ ] Pedir cotización a un vendedor comercial de datasets DMS, para tener el precio de la vía limpia.
- [ ] Conseguir una flota o un vehículo con conductor para grabar (se necesita en la fase 6).
- [ ] Revocar el token de GitHub que quedó en texto plano en el chat del 24 de noviembre.
