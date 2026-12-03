# ADR 015 — La licencia de un modelo se verifica en los pesos, no en el repositorio

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 3 de diciembre de 2026

## Contexto

Se buscaron datasets de somnolencia de uso libre en Hugging Face, Kaggle, Roboflow, Zenodo, IEEE DataPort y
GitHub para entrenar el detector. **Ninguna fuente pública está limpia para entrenar los pesos de un producto
comercial.** O la procedencia es clara y la licencia prohíbe el uso comercial (DROZY, CEW, RT-BENE, UL-DD),
o la etiqueta es permisiva y la procedencia es turbia. La segunda cubeta es la peligrosa porque *parece*
resuelta: en Roboflow Universe, CC BY 4.0 es el valor por defecto cuando quien sube no especifica licencia,
y quien sube rara vez es dueño de las imágenes. Lo mismo pasa con los pesos: InsightFace tiene código MIT
que dice "no limitation for both academic and commercial usage" y pesos "for non-commercial research
purposes only", **en el mismo repositorio**.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Confiar en la licencia del repositorio | Es lo que todo el mundo hace | Es falso con frecuencia, y el patrón código permisivo / pesos restringidos es el caso por defecto, no la excepción |
| Confiar en la etiqueta de la plataforma | Rápido | Un CC BY 4.0 puesto por quien no es dueño de las imágenes no otorga nada. Roboflow no representa nada sobre la procedencia |
| **Verificar la licencia de los pesos y su procedencia, caso por caso** | Es la única que aguanta una pregunta del cliente o de un abogado | Lento, y descarta modelos que son técnicamente mejores |

## Decisión

Para cada modelo preentrenado se verifica la licencia **del artefacto de pesos** y su procedencia aguas
arriba, y queda escrita en `DATASETS.md` con la cita de la fuente. Un peso cuya licencia no se pueda
establecer no entra al producto, aunque sea mejor. YuNet (OpenCV Zoo) cumple: MIT en código y en pesos. Los
datasets públicos sirven para **medir**, no para entrenar lo que se vende.

## Consecuencia

Esto confirma el diseño de tres etapas del detector por una razón que no estaba prevista: **confina el
problema de licencias a la etapa 1**, la de rostro y landmarks, que es la única que necesita millones de
imágenes y la única que no entrenamos nosotros. La etapa 2 necesita miles de recortes, no millones, y esos
los grabamos nosotros —que es lo que ya exigía la restricción técnica de entrenar con la misma cámara IR que
verá en producción (ADR 008)—. Queda pendiente verificar los pesos de MediaPipe en su model card y la
procedencia de YuNet aguas arriba, y pedir cotización a un vendedor comercial de datasets DMS para tener el
precio de la vía limpia.
