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

Terminar la fase 0:
1. CI con lint, pruebas y escáner de secretos.
2. **Contrato de eventos v1** (la pieza de diseño real de esta fase).
3. ADRs de las decisiones ya tomadas.
4. Investigación de hardware, sin comprar.

### Bloqueos y gestiones externas en curso

- [ ] Solicitar datasets NTHU-DDD y DMD (tardan semanas en aprobar).
- [ ] Conseguir una flota o un vehículo con conductor para grabar (se necesita en la fase 6).
- [ ] Revocar el token de GitHub que quedó en texto plano en el chat del 24 de noviembre.
