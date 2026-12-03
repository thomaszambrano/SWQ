# ADR 004 — Un solo Postgres administrado como base

**Estado:** aceptada &nbsp;·&nbsp; **Fecha:** 24 de noviembre de 2026

## Contexto

El caso es una máquina de estados: necesita transacciones y restricciones, no "eventual". La telemetría, en
cambio, es escritura masiva y lectura por rango de tiempo, que es el perfil de una base de series. El sistema
anterior corría Supabase self-hosted, lo que dejó un fork de 41 MB dentro del repositorio y una operación que
no aportaba nada al producto.

## Opciones consideradas

| Opción | A favor | En contra |
|---|---|---|
| Supabase self-hosted | Control total | Operarlo no aporta al producto. Ya se pagó ese costo una vez |
| Postgres más una base de series aparte | Cada carga en su herramienta | Dos bases que operar y consultas que ya no se pueden cruzar en una transacción |
| Base documental | Esquema flexible | El caso necesita restricciones. Un estado inválido en una máquina de estados es un caso perdido |
| **Un Postgres administrado** | Transacciones para el caso y particiones por tiempo para la telemetría, en el mismo motor | Con mucho volumen hay que ocuparse de las particiones a mano si el proveedor no trae Timescale |

## Decisión

Un solo Postgres administrado (Neon, Supabase Cloud o RDS). La telemetría va particionada por tiempo, con
TimescaleDB si el proveedor lo ofrece o con particiones nativas por rango y un cron de retención. Y un patrón
outbox en la base para publicar al worker, de modo que un evento aceptado no se pierda si el worker está caído.

## Consecuencia

La telemetría cruda se retiene semanas, no para siempre; los eventos y los casos sí se guardan. Queda una
decisión pendiente que depende del proveedor: si hay Timescale disponible, la telemetría va en hypertable, y
si no, en particiones nativas. No se agrega una segunda base hasta que un número medido lo pida.
