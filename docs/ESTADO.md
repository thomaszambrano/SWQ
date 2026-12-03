# Estado

Se actualiza al final de cada sesión de trabajo. Quien llegue nuevo lee esto primero.

---

## Última actualización: 3 de diciembre de 2026

### Dónde vamos

**Fase 0 del plan** (cimientos). **0.3 y 0.4 están hechas:** el contrato de eventos existe, los tres
lenguajes compilan contra él y las pruebas de conformidad de los tres leen el mismo corpus; y las decisiones
quedaron registradas en `docs/adr/`. Siguen 0.5 (hardware sobre papel) y 0.6 (las gestiones externas).

### Hecho el 3 de diciembre

- `docs/DATASETS.md`: inventario de datasets con licencias **verificadas en la fuente**, los borradores
  de solicitud a NTHU-DDD y DMD, y una sección nueva sobre licencias de pesos preentrenados.
- Búsqueda de datasets de uso libre para entrenar. Resultado: **no existe ninguno limpio**. Ver abajo.
- **Taxonomía v1 decidida:** 17 tipos en 6 familias, con señales, eventos y casos separados como tres
  contratos. Queda escrita en `PLAN.md` §2, subfase 0.3.
- La definición del MVP pasó a **incidentes por 1.000 km monitoreados**, con su cobertura.
- **El contrato de eventos v1, escrito y verificado en los tres lenguajes.** 17 payloads en Pydantic, el
  sobre con sus cuatro validadores, el JSON Schema versionado, los tipos de TypeScript y Kotlin generados
  desde él, y un corpus de 43 archivos escritos a mano que leen las pruebas de los tres lenguajes.
  Python 163 pruebas, TypeScript 46, Kotlin 6. CI tiene ahora un trabajo por lenguaje y un paso que
  regenera los artefactos y falla si algo quedó desfasado.
- Toolchain de TypeScript (pnpm 12 + biome 2) y un módulo Gradle de JVM puro con kotlinx.serialization.
- **Los ADR, subfase 0.4: dieciséis archivos en `docs/adr/`.** Los doce del plan, que eran decisiones ya
  tomadas y vivían sólo en `ARQUITECTURA.md` y en este archivo, más cuatro que salieron al construir el
  contrato: la taxonomía de 17 tipos, `shift_id` en vez de `driver_id`, la licencia verificada en los pesos
  y la métrica por kilómetro monitoreado. Cada uno trae las opciones descartadas y, en la última sección, el
  costo que ya aceptamos — que es la parte que sirve dentro de seis meses.
- `tests/test_adr.py`: la regla "toda decisión no obvia agrega un ADR" no quedó declarada en un README. La
  prueba comprueba numeración sin huecos, las cuatro secciones, el índice completo y que no haya una
  referencia a un ADR que no existe.

### El reparto de validación entre los tres lenguajes

Esto salió al escribir las pruebas y conviene tenerlo a la vista, porque "validamos contra el esquema"
suena a que valida todo:

| Capa | De las 21 reglas, atrapa | Qué se le escapa |
|---|---|---|
| Pydantic, en el servidor | 21 | Nada. Es la puerta |
| JSON Schema, y por lo tanto `ajv` en la consola | 11 | Todo lo que compara dos campos entre sí |
| kotlinx.serialization, en el equipo | 3 | Rangos, patrones, listas vacías, formatos de fecha |

JSON Schema no puede expresar "`perclos` tiene que superar a `threshold`": no hay forma de comparar dos
campos. Y kotlinx comprueba forma, no restricciones. Los números están fijos en pruebas, así que moverlos
tiene que ser una decisión.

La consecuencia para la fase 5: **el equipo no puede detectar que armó un evento inválido.** Lo encola y
lo manda, y el rechazo llega del servidor cuando el hecho ya pasó. Así que un 422 no puede contar como
entregado — si la cola borra el evento al recibir un 4xx, la evidencia se pierde en el único lugar donde
todavía existía.

### Una trampa de macOS que costó un rato

Los cuatro paquetes del workspace dejaron de importar sin un solo mensaje de error. Causa: algo en la
máquina le pone la bandera `UF_HIDDEN` a los archivos de `.venv/lib/python3.13/site-packages`, y
**Python 3.13 se salta en silencio los `.pth` marcados como ocultos** (`site.addpackage` retorna sin
avisar). No es uv: una instalación recién hecha sale limpia y queda oculta minutos después.

Arreglado de raíz haciendo que `pytest` importe los paquetes por ruta (`pythonpath` en `pyproject.toml`)
en vez de depender de la instalación editable. `chflags nohidden .venv/lib/python3.13/site-packages/*.pth`
desbloquea `uv run` cuando vuelva a pasar.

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

Esta tabla queda como resumen. **El lugar donde viven las decisiones ahora es [`docs/adr/`](adr/)**, con las
opciones descartadas y la consecuencia de cada una; este archivo se reescribe cada sesión y un ADR no se
vuelve a tocar.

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
| Generador de tipos **propio**, en Python, en vez de `json-schema-to-typescript` más algo para Kotlin | El esquema es nuestro y es regular, y lo que hace falta en Kotlin es una forma concreta (`sealed interface` con `@JsonClassDiscriminator`) que los generadores genéricos no producen bien. Dos cadenas de herramientas externas para lograr algo peor no se paga. La defensa contra un generador propio con bugs es que lo generado tiene que compilar y pasar el corpus |
| El corpus de oro se escribe **a mano**, nunca generado desde los modelos | Generado sólo probaría el generador. A mano, los archivos **son** la especificación, y un cambio que rompa el contrato tiene que romper un archivo |
| Las reglas que cruzan campos viven **sólo en el servidor** | JSON Schema no puede comparar dos campos, así que de las 21 reglas la consola ve 11 y el equipo 3. El servidor es la puerta; el equipo y la consola sólo tienen que coincidir en la estructura |
| El sobre lleva `shift_id`, **no `driver_id`** | El equipo no debería afirmar identidad en cada evento. Un turno mal marcado se corrige con un `UPDATE` en vez de reescribir el histórico, y el dato personal queda en una tabla en vez de en millones de filas |

### Siguiente tarea

Terminar la fase 0, que quedó desglosada en subfases en `PLAN.md` §2:

| Subfase | Estado |
|---|---|
| 0.1 Repositorio y estructura | **Hecho** |
| 0.2 Herramientas y CI | **Hecho y verificado** (el toolchain de TypeScript se pospuso a 0.3) |
| 0.3 **Contrato de eventos v1** | **Hecho y verificado.** Los tres lenguajes compilan contra el mismo contrato y leen el mismo corpus |
| 0.4 Los ADR de las decisiones ya tomadas | **Hecho.** Dieciséis, y una prueba que sostiene la regla |
| 0.5 Hardware investigado, sin comprar | Pendiente |
| 0.6 Gestiones externas (datasets, flota) | Pendiente |

Lo inmediato: **0.5, el hardware sobre papel.** No es una compra: es fijar los requisitos antes de comparar
modelos (longitud de onda, iluminador IR, resolución y fps para medir parpadeo, SoC con NPU y delegado
disponible, rango térmico real de una cabina al sol, alimentación de 12 y 24 V) y, sobre todos ellos, el que
descarta de entrada a la mayoría de los equipos DMS comerciales: **que dejen instalar nuestra app con
permisos de servicio en primer plano.** La salida es una tabla con tres candidatos, una elección escrita con
su motivo y el costo por equipo.

0.6 son trámites que no son código y por eso se olvidan hasta que bloquean; dos de ellos necesitan una
decisión que no puedo tomar yo (ver abajo).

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
