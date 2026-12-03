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
