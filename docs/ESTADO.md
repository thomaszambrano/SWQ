# Estado

Se actualiza al final de cada sesión de trabajo. Quien llegue nuevo lee esto primero.

---

## Última actualización: 24 de noviembre de 2026

### Dónde vamos

**Fase 0 del plan** (cimientos). No hay código de producto todavía.

### Hecho en esta sesión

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
| Los datasets públicos sirven para **medir**, no para entrenar lo que se vende | Todos son de licencia académica o de investigación. Ver `DATASETS.md` |

### Siguiente tarea

Terminar la fase 0, que quedó desglosada en subfases en `PLAN.md` §2:

| Subfase | Estado |
|---|---|
| 0.1 Repositorio y estructura | **Hecho** |
| 0.2 Herramientas y CI | **Hecho y verificado** (el toolchain de TypeScript se pospuso a 0.3) |
| 0.3 **Contrato de eventos v1** | Siguiente. Es la pieza de diseño de la fase |
| 0.4 Los doce ADR de las decisiones ya tomadas | Pendiente |
| 0.5 Hardware investigado, sin comprar | Pendiente |
| 0.6 Gestiones externas (datasets, flota) | Pendiente |

Lo inmediato: el contrato de eventos de 0.3, como borrador para revisar antes de fijarlo. Falta decidir
la taxonomía v1 (está propuesta en `PLAN.md` §2, subfase 0.3).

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

- [ ] Solicitar datasets NTHU-DDD y DMD (tardan semanas en aprobar).
- [ ] Conseguir una flota o un vehículo con conductor para grabar (se necesita en la fase 6).
- [ ] Revocar el token de GitHub que quedó en texto plano en el chat del 24 de noviembre.
