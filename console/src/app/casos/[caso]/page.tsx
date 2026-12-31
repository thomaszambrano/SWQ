import Link from "next/link";
import { notFound, redirect } from "next/navigation";

import { Barra } from "@/componentes/Barra";
import { Momento } from "@/componentes/Momento";
import {
  accion,
  CODIGO_EN_PANTALLA,
  duracion,
  ESTADO_EN_PANTALLA,
  reloj,
  SEVERIDAD_EN_PANTALLA,
} from "@/formato";
import { caso as pedirCaso } from "@/ops/cliente";
import { ErrorDeOps, enPantalla } from "@/ops/errores";
import { exigirToken, quien } from "@/ops/sesion";
import type { DetalleDelCaso } from "@/ops/tipos";

import { Botonera } from "./Botonera";

export const dynamic = "force-dynamic";

/**
 * El caso con su evidencia adentro.
 *
 * El orden de la pantalla es el orden en que se decide: primero qué pasó y a quién, después
 * los eventos que lo componen —con el payload entero, porque es la prueba—, y al final la
 * auditoría. El mapa va a entrar acá cuando exista, como contexto del caso y nunca como
 * pantalla de inicio; la decisión es del ADR 001 y está escrita en el README del paquete.
 */
export default async function Caso({ params }: { params: Promise<{ caso: string }> }) {
  const { caso: id } = await params;

  let token: string;
  try {
    token = await exigirToken();
  } catch {
    redirect("/entrar");
  }

  let detalle: DetalleDelCaso;
  try {
    detalle = await pedirCaso(token, id);
  } catch (causa) {
    if (causa instanceof ErrorDeOps && causa.esDeSesion) redirect("/entrar");
    if (causa instanceof ErrorDeOps && causa.tipo === "caso-no-existe") notFound();
    if (causa instanceof ErrorDeOps) {
      return (
        <>
          <Barra nombre={(await quien())?.name ?? null} />
          <main>
            <p className="aviso" role="alert">
              {enPantalla(causa.problema)}
            </p>
          </main>
        </>
      );
    }
    throw causa;
  }

  const yo = await quien();

  return (
    <>
      <Barra nombre={yo?.name ?? null} />
      <main>
        <p>
          <Link href="/casos">← Cola</Link>
        </p>

        <h2 style={{ display: "flex", alignItems: "center", gap: "12px", margin: "8px 0" }}>
          <span className={`etiqueta sev-${detalle.severity}`}>
            {SEVERIDAD_EN_PANTALLA[detalle.severity]}
          </span>
          <span>{ESTADO_EN_PANTALLA[detalle.state]}</span>
          {detalle.overdue ? <span className="vencido">vencido</span> : null}
        </h2>

        <dl
          style={{
            display: "grid",
            gridTemplateColumns: "auto 1fr auto 1fr",
            gap: "4px 16px",
            maxWidth: "60rem",
          }}
        >
          <Dato nombre="Abierto">
            <Momento cuando={detalle.opened_at} />
          </Dato>
          <Dato nombre="Plazo">
            {detalle.sla_due_at === null ? (
              <span className="tenue">sin plazo</span>
            ) : (
              <span className={detalle.overdue ? "vencido" : undefined}>
                <Momento cuando={detalle.sla_due_at} />
              </span>
            )}
          </Dato>
          <Dato nombre="Conductor">
            {detalle.driver_name ?? <span className="tenue">{detalle.driver_ref ?? "—"}</span>}
          </Dato>
          <Dato nombre="Vehículo">
            {detalle.plate ?? <span className="tenue">{detalle.device_id ?? "—"}</span>}
          </Dato>
          <Dato nombre="Dueño">
            {detalle.assigned_to ?? <span className="tenue">sin tomar</span>}
          </Dato>
          <Dato nombre="Acuse">
            {detalle.acknowledged_at === null ? (
              <span className="tenue">todavía no</span>
            ) : (
              <span className="atendido">
                a los{" "}
                {duracion(
                  (Date.parse(detalle.acknowledged_at) - Date.parse(detalle.opened_at)) / 1000,
                )}
              </span>
            )}
          </Dato>
          {detalle.resolution_code !== null ? (
            <Dato nombre="Motivo">
              {CODIGO_EN_PANTALLA[detalle.resolution_code] ?? detalle.resolution_code}
              {detalle.cause ? ` · ${detalle.cause}` : ""}
            </Dato>
          ) : null}
        </dl>

        <Botonera caso={detalle} yo={yo?.operator_id ?? null} />

        <h3>Evidencia</h3>
        <p className="tenue" style={{ marginTop: "-8px", fontSize: "0.85rem" }}>
          Los {detalle.events.length === 1 ? "evento" : `${detalle.events.length} eventos`} que
          componen el caso, como los mandó el equipo. La consola no puede escribir eventos (ADR 012
          y 024): esto es prueba de que algo pasó, no una opinión de la central.
        </p>
        <table className="cola">
          <thead>
            <tr>
              <th>Seq</th>
              <th>Cuándo</th>
              <th>Tipo</th>
              <th>Severidad</th>
              <th>Payload</th>
            </tr>
          </thead>
          <tbody>
            {detalle.events.map((evento) => (
              <tr key={evento.event_id} className={`sev-${evento.severity}`}>
                <td>{evento.seq}</td>
                <td title={reloj(evento.occurred_at)}>
                  <Momento cuando={evento.occurred_at} />
                </td>
                <td>{evento.kind}</td>
                <td>{SEVERIDAD_EN_PANTALLA[evento.severity]}</td>
                <td>
                  <code style={{ fontSize: "0.75rem", wordBreak: "break-all" }}>
                    {JSON.stringify(evento.payload)}
                  </code>
                </td>
              </tr>
            ))}
          </tbody>
        </table>

        <h3>Auditoría</h3>
        <ol style={{ paddingLeft: "1.2rem" }}>
          {detalle.activity.map((paso, indice) => (
            // La auditoria es append-only y llega ordenada, de modo que una fila nunca cambia de
            // posicion, y no trae identificador propio: dos acciones del mismo instante son
            // indistinguibles sin el indice.
            // biome-ignore lint/suspicious/noArrayIndexKey: la fila no se reordena ni tiene id
            <li key={`${paso.at}-${indice}`}>
              <span className="tenue">{reloj(paso.at)}</span> · {paso.actor ?? "el sistema"}{" "}
              {accion(paso.action)}
              {paso.note ? <>: {paso.note}</> : null}
            </li>
          ))}
        </ol>
      </main>
    </>
  );
}

function Dato({ nombre, children }: { nombre: string; children: React.ReactNode }) {
  return (
    <>
      <dt className="tenue">{nombre}</dt>
      <dd style={{ margin: 0 }}>{children}</dd>
    </>
  );
}
