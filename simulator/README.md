# simulator

**Qué vive aquí:** el equipo falso. Reproduce un clip, produce eventos reales del contrato, mantiene su outbox
y los sube, con modo sin señal y modo reloj desfasado.

**Qué no:** atajos. Si el simulador puede hacer algo que el equipo real no podría, deja de servir para probar.

**Qué hay hoy:** `reloj.py` (hora de pared que miente, monótono que no), `outbox.py` (cola acotada con la
política de descarte del ADR 020), `eventos.py` (arma el sobre, una sola vez y bien), `transporte.py`
(protocolo de entrega y servidor en memoria que deduplica por `event_id`), `hostilidad.py` (red que pierde,
corta, acepta a medias y desordena, más tipos de evento del futuro) y `equipo.py` (el lazo: turno, viaje,
monitoreo, descarte declarado y reintento con espera creciente).

**Cómo se usa:** todo es explícito y determinista. El tiempo avanza cuando se le dice, el azar va por una
semilla fija, y una corrida que falla se puede volver a correr igual.
