"use client";

import { useActionState } from "react";
import { useFormStatus } from "react-dom";

import { CODIGO_EN_PANTALLA } from "@/formato";
import type { DetalleDelCaso } from "@/ops/tipos";
import { CODIGOS_DE_RESOLUCION } from "@/ops/tipos";

import {
  acusarRecibo,
  anotarCaso,
  cerrarCaso,
  devolver,
  type Resultado,
  resolverCaso,
  tomar,
} from "./acciones";

/**
 * Lo que se le puede hacer al caso, y nada más que eso.
 *
 * Qué botones se ven sale del estado del caso, y es una copia de la máquina de estados de la
 * base —no la autoridad—. La diferencia importa: esconder «cerrar» en un caso sin resolver es
 * amabilidad con el operador, no una regla; la regla está en `swq_cerrar_caso` y seguiría
 * valiendo aunque alguien mandara el formulario a mano (ADR 035). Por eso nada de esto
 * comprueba el estado antes de mandar: si la pantalla se equivocó, la base contesta 409 y el
 * operador ve «alguien ya movió este caso», que es la verdad.
 *
 * `if_assigned_to` viaja en un campo oculto con el dueño que esta pantalla vio. Es el seguro
 * de los dos clics: si el caso cambió de manos mientras tanto, el `POST` se rechaza en vez de
 * pisar a la otra persona en silencio.
 */

const codigosDeResolucion = CODIGOS_DE_RESOLUCION.filter((codigo) => codigo !== "expired");
// `expired` no se ofrece: lo pone el barrido del reloj al cerrar lo que nadie atendió
// (ADR 031). Una persona que marcara «vencido» a mano estaría contando como vencimiento
// automático algo que sí se miró, y eso es ensuciar el indicador con el que se evalúa el turno.

function Boton({ children, principal }: { children: React.ReactNode; principal?: boolean }) {
  const { pending } = useFormStatus();
  return (
    <button type="submit" className={principal ? "principal" : undefined} disabled={pending}>
      {pending ? "…" : children}
    </button>
  );
}

function Aviso({ resultado }: { resultado: Resultado | null }) {
  if (resultado === null || resultado.error === null) return null;
  return (
    <p className="aviso" role="alert">
      {resultado.error}
      {resultado.peticion ? <code className="peticion">{resultado.peticion}</code> : null}
    </p>
  );
}

const fila: React.CSSProperties = {
  display: "flex",
  gap: "8px",
  alignItems: "flex-end",
  flexWrap: "wrap",
  margin: "8px 0",
};

export function Botonera({ caso, yo }: { caso: DetalleDelCaso; yo: string | null }) {
  const [deTomar, accionTomar] = useActionState<Resultado | null, FormData>(tomar, null);
  const [deSoltar, accionSoltar] = useActionState<Resultado | null, FormData>(devolver, null);
  const [deAcusar, accionAcusar] = useActionState<Resultado | null, FormData>(acusarRecibo, null);
  const [deResolver, accionResolver] = useActionState<Resultado | null, FormData>(
    resolverCaso,
    null,
  );
  const [deCerrar, accionCerrar] = useActionState<Resultado | null, FormData>(cerrarCaso, null);
  const [deAnotar, accionAnotar] = useActionState<Resultado | null, FormData>(anotarCaso, null);

  const esMio = yo !== null && caso.assigned_to === yo;
  const abierto = caso.state !== "closed" && caso.state !== "auto_closed";
  const ocultos = (
    <>
      <input type="hidden" name="caso" value={caso.id} />
      <input type="hidden" name="if_assigned_to" value={caso.assigned_to ?? ""} />
    </>
  );

  return (
    <section style={{ margin: "16px 0", paddingTop: "8px", borderTop: "1px solid var(--borde)" }}>
      <Aviso resultado={deTomar} />
      <Aviso resultado={deSoltar} />
      <Aviso resultado={deAcusar} />
      <Aviso resultado={deResolver} />
      <Aviso resultado={deCerrar} />
      <Aviso resultado={deAnotar} />

      {abierto && !esMio ? (
        <form action={accionTomar} style={fila}>
          {ocultos}
          <Boton principal>
            {caso.assigned_to === null ? "Tomar el caso" : `Quitárselo a ${caso.assigned_to}`}
          </Boton>
        </form>
      ) : null}

      {abierto && esMio ? (
        <div style={fila}>
          {caso.acknowledged_at === null ? (
            <form action={accionAcusar}>
              {ocultos}
              <Boton principal>Lo estoy atendiendo</Boton>
            </form>
          ) : null}
          <form action={accionSoltar}>
            {ocultos}
            <Boton>Devolver a la cola</Boton>
          </form>
        </div>
      ) : null}

      {abierto && caso.state !== "resolved" ? (
        <form action={accionResolver} style={fila}>
          {ocultos}
          <label style={{ margin: 0, width: "14rem" }}>
            Resolver con motivo
            <select name="resolution_code" required defaultValue="">
              <option value="" disabled>
                Elegir…
              </option>
              {codigosDeResolucion.map((codigo) => (
                <option key={codigo} value={codigo}>
                  {CODIGO_EN_PANTALLA[codigo] ?? codigo}
                </option>
              ))}
            </select>
          </label>
          <label style={{ margin: 0, width: "20rem" }}>
            Qué pasó
            <input name="cause" maxLength={200} placeholder="opcional, 200 caracteres" />
          </label>
          <Boton>Resolver</Boton>
        </form>
      ) : null}

      {caso.state === "resolved" ? (
        <form action={accionCerrar} style={fila}>
          {ocultos}
          <Boton principal>Cerrar el caso</Boton>
          <span className="tenue">
            El motivo ya está puesto desde que se resolvió: cerrar no vuelve a pedirlo.
          </span>
        </form>
      ) : null}

      <form action={accionAnotar} style={fila}>
        {ocultos}
        <label style={{ margin: 0, width: "32rem" }}>
          Anotar
          <input name="note" required placeholder="Queda en la auditoría, con tu nombre" />
        </label>
        <Boton>Anotar</Boton>
      </form>
    </section>
  );
}
