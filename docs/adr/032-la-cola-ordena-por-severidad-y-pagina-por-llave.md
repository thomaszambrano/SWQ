# ADR 032 — La cola ordena por severidad y pagina por llave, no por desplazamiento

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 25 de diciembre de 2026

## Contexto

`ops-api` tiene un endpoint que es la pantalla principal de la consola y el que más veces se va a
ejecutar en todo el sistema: la cola de casos abiertos, que un operador deja abierta ocho horas y que se
refresca sola. El `PLAN.md` la describe en seis palabras —«ordenada por severidad y SLA»— y esas seis
palabras esconden dos preguntas que hay que contestar antes de escribir el `order by`.

La primera es **cuál de los dos manda**. Un caso tiene severidad (`info`, `warning`, `critical`) y tiene
plazo (`sla_due_at`, que el worker calcula al abrirlo según el ADR 030). A las 10:04 la cola puede tener
un `info` que venció a las 08:00 y un `critical` que vence a las 10:08, y no hay orden que ponga a los
dos primero. La respuesta no sale de la técnica: sale de qué mide cada cosa. El plazo mide una promesa
nuestra —cuánto dijimos que íbamos a tardar—, y vencerlo es una falla de servicio. La severidad mide lo
que le puede estar pasando a una persona a 90 km/h en este momento.

La segunda es **cómo se recorre**. La cola no es una tabla que alguien consulta: es una lista que alguien
está trabajando, y mientras la trabaja el worker abre casos nuevos, escala otros de `warning` a
`critical` y el barrido cierra los abandonados. El `limit/offset` de siempre supone que la lista no se
mueve entre una página y la siguiente, y acá se mueve por diseño.

Hay un detalle más, que parece de implementación y no lo es. `severity` es `varchar`, así que el orden
alfabético dice `critical < info < warning`: casi exactamente el inverso del que importa. Y
`sla_due_at` admite nulos —un caso que el worker abrió sin plazo—, así que el orden ascendente de
Postgres, que pone los nulos al final... pero sólo en `asc`, y `nulls first` en `desc`, es una fuente de
sorpresas justo en la consulta que no se puede equivocar.

## Opciones consideradas

**Ordenar por plazo y mostrar la severidad como color.** Es lo que hace casi cualquier bandeja de
tickets, y tiene la ventaja de que la cola se lee como una agenda: lo de arriba es lo que se vence
primero. Pero convierte la pantalla en un cronómetro de nuestra propia promesa. Con SLA de cinco minutos
para `critical` y de una hora para `warning` (ADR 030), un pico de `warning` de hace una hora empuja
hacia abajo los `critical` de hace tres minutos — exactamente al revés de lo que hay que atender.

**Ordenar por un puntaje combinado.** Un número que mezcle severidad, tiempo desde la apertura y tiempo
hasta el vencimiento, de esos que se afinan con constantes. Se descartó por una razón vieja: un orden
que nadie puede explicar en una frase es un orden que el operador no va a confiar, y cuando el operador
no confía en el orden deja de usar la cola y se pone a buscar a mano. Además, un puntaje sobre columnas
mutables no se puede indexar ni paginar por llave.

**`limit/offset`.** Es una línea de SQL y funciona perfecto en una tabla quieta. Acá: la página 1 trae
los casos 1–50, entretanto el worker abre dos críticos, y la página 2 (`offset 50`) empieza donde ahora
están los casos 49 y 50 — así que la consola muestra dos veces dos casos y nunca muestra los dos que
quedaron en los lugares 51 y 52. Peor que la repetición es el salto: un caso que nadie vio porque entró
un caso más grave.

**Paginación por llave (`keyset`).** La página siguiente se pide por el valor exacto de las columnas por
las que se ordena, no por cuántas filas saltarse. Cuesta armar el cursor y obliga a que el orden sea
total —de ahí que el `id` entre como tercer criterio—, y a cambio ninguna inserción descoloca nada.

**Devolver el total.** Un `count(*)` con los mismos filtros, para pintar «127 casos abiertos». Es un
segundo recorrido completo de la consulta en cada página, para un número que ya cambió cuando llega a la
pantalla y que, para trabajar una cola, no sirve: lo que hace falta es qué sigue, no cuántos faltan.

## Decisión

**El orden es `(severidad descendente, vencimiento ascendente, id)` y la severidad manda.** El rango de
la severidad lo arma un `case` construido desde `ORDEN_DE_SEVERIDAD` —que por eso se mudó de
`worker/reglas.py` a `db/enums.py`, donde el worker y la cola lo comparten—, nunca escrito a mano. Una
severidad que el orden no conozca cae al final en vez de reventar la consulta, igual que en el worker.
El vencimiento se normaliza con `coalesce(sla_due_at, 'infinity'::timestamptz)`, así que un caso sin
plazo va al final de su severidad y no al principio de la pantalla.

**`vencido` viaja como bandera (`overdue`) y como filtro (`?vencidos=`), no como criterio de orden.** Un
plazo vencido es información que el operador tiene que ver y por la que tiene que poder filtrar; lo que
no es, es la razón por la que algo está arriba.

**Se pagina por llave.** El cursor es ese mismo trío, en base64url, y el `where` es una comparación de
filas: `(rango, vencimiento, id) > (:rango, :vence, :caso)`. Es la razón por la que el vencimiento usa
`'infinity'` en vez de `nulls last`: una fila con un nulo adentro no se compara —devuelve `null`, que no
es `true`— y la paginación se detendría en el primer caso sin plazo. El cursor es opaco pero no secreto:
va cifrado para que nadie lo arme a mano, y uno que no se entiende se rechaza con 400 en vez de
ignorarse, porque un cursor tratado como «desde el principio» hace que la consola repita la primera
página para siempre sin que nadie vea un error.

**No hay total.** Hay `next`, y es nulo cuando la página no salió llena.

**El filtro por omisión es `resolved_at is null`**, que es literalmente el predicado del índice parcial
`ix_cases_abiertos`. No es una comodidad: es que la consulta que la consola repite cada pocos segundos
se resuelva contra un índice del tamaño de la cola abierta y no del histórico entero. Pedir `?estado=`
explícitamente reemplaza ese filtro, que es como se consulta lo ya cerrado.

## Consecuencia

La cola se lee como lo que es: primero lo que puede matar a alguien, y dentro de eso, lo que se vence
antes. Un pico de `warning` no entierra un `critical`, y el operador puede explicar el orden en una
frase, que es la condición para que lo use.

Lo que la llave **no** arregla, y queda escrito acá porque es el precio y no un olvido: un caso que sube
de severidad a mitad del recorrido salta hacia atrás en el orden y no vuelve a aparecer en las páginas
siguientes. Es inevitable al ordenar por una columna que cambia, y es mucho más barato que lo del
`offset`, donde cada inserción descoloca todas las páginas siguientes. El refresco de la consola empieza
de nuevo desde la primera página, así que el caso reaparece en el siguiente ciclo.

Y una página exactamente llena devuelve un `next` que no trae nada. Saber que no hay más cuesta una
consulta extra en **cada** página; gastarla siempre para ahorrarse la última es el peor reparto posible.

El orden y la llave son la misma expresión, así que cambiar el orden es cambiar el formato del cursor.
El día que pase, los cursores en vuelo dejan de servir: se rechazan con 400 y la consola vuelve a pedir
la primera página, que es el único final aceptable de ese cambio.
