# detector

**Qué vive aquí:** el motor de detección en Python. `core/` son las features y las reglas (es lo que se porta
a Kotlin), `harness/` es el arnés de reproducción y sus métricas, `training/` el entrenamiento de las cabezas IR.

**Qué no:** video ni datasets (van fuera del repositorio), pesos de modelos, ni nada que hable con el servidor.

**El lazo que ya corre:** `harness/libreto.py` le toca un clip anotado al equipo simulado de `simulator/` y
mide lo que llega al servidor, no lo que el equipo quiso mandar. La dependencia va en esa dirección y no en
la contraria (ADR 021): el equipo no sabe qué es una anotación ni con qué métrica lo miden.

    python -m swq_detector.harness reproducir anotacion.json corridas/simulada-02 \
        --latencia-ms 400 --pierde 3 --falsa-alarma-ms 95000 --ciego 120000:180000
    python -m swq_detector.harness evaluar corridas/simulada-02
    python -m swq_detector.harness sensibilidad corridas/simulada-02

**La tolerancia sin medir del ADR 019:** `harness/sensibilidad.py` no dice cuál es la tolerancia
correcta —eso sale del acuerdo entre dos etiquetadores y hoy no existe—, dice cuánto de la cifra
publicada la decide esa constante. Si entre ±500 y ±3000 ms la tasa no se mueve, la deuda es
contable; si se mueve veinte puntos, el número es en buena parte la constante.

**De dónde sale una anotación:** de una hoja de marcas que escribió una persona, no a mano. El criterio está
en [`docs/ETIQUETADO.md`](../docs/ETIQUETADO.md) y la decisión de fondo en el ADR 022: se marca lo observable
—cierres, miradas, conducción— y los episodios, el PERCLOS y el denominador se derivan por regla con los
umbrales escritos en la hoja. La hoja es el artefacto que se versiona; `anotacion.json` se regenera de ella.

    python -m swq_detector.harness etiquetar marcas/nocturno-01-ana.txt corridas/nocturno-01/anotacion.json
    python -m swq_detector.harness acuerdo /tmp/ana.json /tmp/beto.json
