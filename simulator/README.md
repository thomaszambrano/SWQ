# simulator

**Qué vive aquí:** el equipo falso. Reproduce un clip, produce eventos reales del contrato, mantiene su outbox
y los sube, con modo sin señal y modo reloj desfasado.

**Qué no:** atajos. Si el simulador puede hacer algo que el equipo real no podría, deja de servir para probar.

**Qué hay hoy:** `reloj.py` (hora de pared que miente, monótono que no), `outbox.py` (cola acotada con la
política de descarte del ADR 020), `eventos.py` (arma el sobre, una sola vez y bien), `transporte.py`
(el protocolo de entrega, el recibo del ADR 028 y un servidor en memoria que deduplica por `event_id`),
`entrega.py` (el transporte de verdad: HTTP contra `POST /v1/eventos`, con el token de una hora del ADR 027),
`hostilidad.py` (red que pierde, corta, acepta a medias y desordena, más tipos de evento del futuro) y
`equipo.py` (el lazo: turno, viaje, monitoreo, descarte declarado y reintento con espera creciente).

**El recibo tiene tres finales, no dos.** Lo que el servidor confirma se borra; lo que **no menciona** vuelve
a la cola; y lo que **rechaza** de forma definitiva se borra contándolo aparte, porque reintentarlo da el
mismo resultado para siempre y mientras lo reintenta ocupa el lugar de los eventos que sí van a entrar. Un
`403` es el cuarto final y no se reintenta nunca: el equipo revocado deja de hablar.

**Dependencias de ejecución: ninguna.** `entrega.py` usa `urllib` de la biblioteca estándar y no `httpx`.
Lo que corre acá es lo que un Android con poco disco puede correr, y tiene un efecto que conviene: la prueba
de extremo a extremo (`platform/tests/test_modo_avion.py`) necesita un socket de verdad, así que prueba
también la serialización, las cabeceras y los códigos de estado.

**Cómo se usa:** todo es explícito y determinista. El tiempo avanza cuando se le dice, el azar va por una
semilla fija, y una corrida que falla se puede volver a correr igual.
