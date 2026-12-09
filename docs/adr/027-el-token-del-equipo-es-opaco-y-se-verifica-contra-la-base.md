# ADR 027 — El token del equipo es opaco y se verifica contra la base, no un JWT

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 9 de diciembre de 2026

## Contexto

El ADR 005 decidió que la identidad en la ingesta es del equipo y no del usuario, y dejó sin decidir la forma
concreta: con qué llega un equipo a `POST /v1/eventos` y cómo el servidor decide, en cada petición, si lo
atiende. Esta decisión es esa forma.

Lo que hay a cada lado del límite condiciona todo lo demás.

- **Del lado del equipo** hay un Android en una cabina ajena (ADR 002), con un secreto de larga vida guardado
  en el `Keystore`. El secreto se aprovisiona una vez, al instalar el aparato, y no vuelve a viajar: cada
  pocas horas se cambia por algo de vida corta.
- **Del lado del servidor** hay un endpoint que ya toca Postgres en la misma petición, porque guardar eventos
  es precisamente escribir en la base.
- **Entre los dos** está el caso que importa: un aparato robado, vendido o con el firmware modificado.
  El ADR 005 ya dijo que cuando eso pasa se revoca el equipo, y el ADR 026 ya dijo que la revocación se le
  informa con un `403` distinguible de los `401`, porque es lo único que hace que deje de hablar. Lo que
  faltaba decidir es **cuánto tarda una revocación en surtir efecto**.

La respuesta por omisión de la industria es un JWT firmado. Es la que más cuesta desarmar, porque no está mal:
en un sistema con muchos servicios que verifican el mismo token sin compartir base, es exactamente lo
correcto. Este no es ese sistema. Hay un Postgres (ADR 004), la ingesta lo toca en cada petición que atiende,
y la fila que habría que leer es un índice único sobre una tabla chica.

El costo de un JWT aquí no es el cómputo, es la ventana. Un token firmado es válido hasta que vence porque
nadie pregunta nada: eso es justo lo que lo hace rápido. Revocar un equipo pasa entonces a significar «el
equipo revocado sigue entrando hasta que su token caduque», y la única manera de acortar esa ventana es
acortar la vida del token, que es acortarla a costa de más viajes a `/token` desde una red mala. Y la manera
de cerrarla de verdad —una lista de revocados que se consulta en cada petición— es la consulta a la base que
el JWT existía para evitar.

## Opciones consideradas

| Opción | A favor | En contra |
| --- | --- | --- |
| **Token opaco verificado contra la base** | Revocar surte efecto en la petición siguiente; el token no dice nada de sí mismo, así que no hay nada que falsificar; sin llaves que rotar ni dependencia nueva | Una consulta más por petición; el estado vive en la base, así que no sirve para un servicio que no la tenga |
| JWT firmado (HS256 o RS256) | Se verifica sin tocar la base; es lo que todos esperan encontrar | La revocación tarda lo que dure el token; hay que administrar y rotar llaves; cerrar la ventana exige la consulta que se quería evitar |
| JWT más lista de revocados | Revocación inmediata | Lo peor de los dos: la consulta por petición *y* la firma, las llaves y el `exp` que mentir |
| Secreto de larga vida en cada petición | Nada que emitir ni que vencer | El secreto del `Keystore` viaja en cada lote; verificarlo con `scrypt` cuesta ~100 ms de CPU por petición, que es inaceptable por diseño |

## Decisión

El equipo manda su secreto a `POST /v1/token` y recibe un token opaco: **32 bytes de `secrets.token_urlsafe`,
sin estructura y sin nada que interpretar**. Vive una hora. En cada petición viaja en `Authorization: Bearer`
y se verifica con una consulta que trae, de una vez, las tres cosas que deciden: a qué equipo pertenece, si
ese equipo está revocado y si el token venció.

Cuatro detalles de forma, porque cada uno es una decisión tomada:

1. **En la base se guarda el `sha256` del token, no el token.** Es el mismo razonamiento por el que no se
   guardan contraseñas: un volcado de `device_tokens` no debe alcanzar para hablar como un equipo. Es
   `sha256` y no `scrypt` porque un token son 32 bytes aleatorios y no hay diccionario que probar contra él;
   el costo de `scrypt` se pagaría en cada petición y no compraría nada.
2. **El secreto de larga vida sí va con `scrypt`**, con los parámetros guardados dentro del hash
   (`scrypt$n$r$p$sal$digest`). Endurecer el costo más adelante no exige una migración ni deja a la flota
   afuera: los hashes viejos siguen verificándose con los parámetros con los que nacieron.
3. **`expires_at` lo calcula Postgres** (`now() + intervalo`), no el proceso de Python. El vencimiento es la
   única cantidad del sistema que se compara contra sí misma en dos momentos distintos, y hacerla depender de
   dos relojes es la clase de error que sólo aparece cuando la máquina se desvía.
4. **No hay columna de revocación en `device_tokens`.** Revocar es `devices.revoked_at`, una sola fila, y la
   consulta de cada petición ya hace el `join`. Una segunda manera de revocar es una segunda manera de
   olvidarse de revocar.

Las credenciales viven en dos tablas propias (`device_credentials`, `device_tokens`) y no en columnas de
`devices`, porque la consola tiene `select` sobre `devices` (ADR 024) y no debe poder leer hashes de
credenciales ni por accidente. Un `select` por columna se rompe con el primer `select *`; una tabla sin
permiso no.

## Consecuencia

Revocar un equipo surte efecto en la petición siguiente, y eso es lo que se compró. La respuesta a «este
aparato ya no es nuestro» deja de ser «esperá a que venza el token».

La ingesta no puede atender una petición autenticada sin la base. No es una pérdida: sin la base tampoco
puede guardar el evento, que es lo único que hace. Pero fija que `/salud` y `/listo` sigan siendo distintos
y que `/token` sea el único endpoint sin autenticar.

Cada petición paga una consulta por índice único sobre una tabla chica, en una petición que ya abre una
transacción. Si algún día aparece un segundo servicio que tenga que verificar el mismo token sin ver la base,
esta decisión se revisa; mientras haya un solo Postgres, el JWT es complejidad sin comprador.

Queda pendiente barrer los tokens vencidos: el índice `ix_device_tokens_expiran` existe justamente para que
ese `delete` sea barato, y el barrido lo hará el worker. Mientras no exista, la tabla crece una fila por
equipo por hora, que para la flota piloto es ruido.
