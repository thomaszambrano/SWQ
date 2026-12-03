# ADR 018 — Un peso sin licencia declarada no se embarca, y la del dato de entrenamiento no se hereda

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

El ADR 015 dejó la regla de verificar la licencia **en los pesos**. Al aplicarla a los dos modelos
candidatos de la etapa 1 aparecieron dos situaciones que la regla no cubría, y cada una necesita una
respuesta distinta:

- **MediaPipe Face Landmarker.** La página oficial de Google no declara licencia ni términos de uso del
  paquete `face_landmarker.task`. Describe los modelos que trae el *bundle* y enlaza la tarjeta de modelo a
  un repositorio de Hugging Face de la comunidad (`litert-community`), que sí dice `apache-2.0` y lo
  atribuye a los PDF de Google. Es decir: la única declaración de licencia que existe la hace un tercero
  sobre un archivo de Google. El código de MediaPipe es Apache-2.0, pero eso es el código.
- **YuNet.** La licencia de los pesos sí está donde tiene que estar: `models/face_detection_yunet/LICENSE`
  es MIT, de Shiqi Yu, y vive en el mismo directorio que el `.onnx`. Pero el dato con el que esos pesos se
  entrenaron es **WIDER Face**, que se publica bajo Creative Commons **BY-NC-ND**: no comercial y sin obras
  derivadas. El autor otorga MIT sobre un peso entrenado con dato no comercial.

La segunda situación no es exclusiva de YuNet: prácticamente todo detector de caras abierto se entrenó sobre
WIDER Face o equivalentes. "Esperar uno limpio" no es una estrategia disponible.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Usar MediaPipe porque "es de Google y el código es Apache-2.0" | Es el modelo con mejor malla de landmarks y el que usa casi todo tutorial | Confunde código con pesos: es el error que el ADR 015 existe para evitar, y acá ni siquiera hay una declaración de Google que citar |
| Aceptar la licencia del espejo de Hugging Face como suficiente | Dice `apache-2.0` y afirma que el archivo es idéntico al de Google | Un tercero no puede otorgar licencia sobre un archivo ajeno. La afirmación de identidad es procedencia, no licencia |
| **No embarcar ningún peso sin licencia declarada por quien lo publica, y no exigir que el dato de entrenamiento sea comercial** | Es verificable con una cita y no depende de resolver una pregunta legal abierta | Deja MediaPipe fuera del producto, que era el camino corto de la etapa 1 |
| Exigir además que el dato de entrenamiento permita uso comercial | Es la postura más conservadora | Descarta todos los modelos de cara abiertos, incluido YuNet, y deja la etapa 1 sin candidato |

## Decisión

Dos reglas, una por situación:

1. **Sin declaración del publicador, el peso no se embarca.** MediaPipe Face Landmarker queda fuera del
   producto. Se puede usar como herramienta de desarrollo y de medición —comparar landmarks, generar
   etiquetas de referencia en banco— porque eso no se distribuye, y queda anotado como tal. Entra al
   producto el día que Google declare la licencia del *bundle* en una página propia.
2. **La licencia del dato de entrenamiento no se hereda hacia el peso.** Nos apoyamos en la concesión
   explícita del autor: Shiqi Yu publica los pesos de YuNet bajo MIT y es quien tiene la posición para
   hacerlo. Que WIDER Face sea BY-NC-ND es una obligación del autor frente al dataset, no una que el
   dataset nos imponga a nosotros. No resolvemos la pregunta —si las restricciones de un dataset alcanzan a
   los pesos entrenados con él es materia abierta y depende de jurisdicción—, la dejamos escrita.

## Consecuencia

Perdemos la malla de 478 puntos y las *blendshapes* de MediaPipe en el producto, que es exactamente la
parte que más trabajo ahorraba, y la etapa 1 queda sostenida por un solo modelo: YuNet, MIT, para detectar
la cara. Los landmarks finos y el estado del ojo pasan a ser trabajo nuestro de la etapa 2, sobre nuestras
propias grabaciones — que era el plan del ADR 008 y del `PLAN_ML_DETECCION.md`, ahora sin la opción de
atajarlo. El riesgo residual de WIDER Face queda **asumido y anotado**, no resuelto: se mitiga con que la
etapa 1 es reemplazable por construcción (las features son el contrato), y si un contrato de cliente exige
garantía de propiedad intelectual sobre el modelo, esto es lo primero que hay que llevarle a un abogado, no
algo que se descubra ahí. La verificación completa, con las citas, está en
[`docs/DATASETS.md`](../DATASETS.md) §4.
