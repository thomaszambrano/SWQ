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

### Siguiente tarea

Terminar la fase 0, que quedó desglosada en subfases en `PLAN.md` §2:

| Subfase | Estado |
|---|---|
| 0.1 Repositorio y estructura | **Hecho** |
| 0.2 Herramientas y CI | **Hecho** (el toolchain de TypeScript se pospuso a 0.3) |
| 0.3 **Contrato de eventos v1** | Siguiente. Es la pieza de diseño de la fase |
| 0.4 Los doce ADR de las decisiones ya tomadas | Pendiente |
| 0.5 Hardware investigado, sin comprar | Pendiente |
| 0.6 Gestiones externas (datasets, flota) | Pendiente |

Lo inmediato: el contrato de eventos de 0.3, como borrador para revisar antes de fijarlo. Falta decidir
la taxonomía v1 (está propuesta en `PLAN.md` §2, subfase 0.3).

### Cómo se trabaja en este repositorio

```
uvx pre-commit install     # una vez: engancha el hook de git
uv sync --all-packages     # entorno de Python
uv run pytest              # pruebas
uv run ruff check . && uv run mypy
```

Python se fija en 3.13 con `.python-version`, y uv lo descarga solo. mypy corre en **estricto** desde el
primer día: activarlo después nunca pasa, porque cuando ya hay código el costo de ponerlo en verde hace que
se posponga para siempre.

### Bloqueos y gestiones externas en curso

- [ ] Solicitar datasets NTHU-DDD y DMD (tardan semanas en aprobar).
- [ ] Conseguir una flota o un vehículo con conductor para grabar (se necesita en la fase 6).
- [ ] Revocar el token de GitHub que quedó en texto plano en el chat del 24 de noviembre.
