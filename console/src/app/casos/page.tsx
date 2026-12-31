import Link from "next/link";
import { redirect } from "next/navigation";

import { Barra } from "@/componentes/Barra";
import { Momento } from "@/componentes/Momento";
import { ESTADO_EN_PANTALLA, SEVERIDAD_EN_PANTALLA } from "@/formato";
import { cola, type FiltrosDeLaCola } from "@/ops/cliente";
import { ErrorDeOps, enPantalla } from "@/ops/errores";
import { exigirToken, quien } from "@/ops/sesion";
import type { CasoEnLaCola, EstadoDeCaso, Severidad } from "@/ops/tipos";
import { ESTADOS, SEVERIDADES } from "@/ops/tipos";

import { Filtros } from "./Filtros";

export const metadata = { title: "Cola · SWQ" };

/** La cola no se cachea nunca. Una cola de casos abiertos servida de una caché es una cola
 * equivocada, y es el error que no se ve: la pantalla responde rápido y miente. */
export const dynamic = "force-dynamic";

/** Lo que llega por la URL. Son los mismos nombres que acepta `ops-api` —en español— para que
 * la dirección de la pantalla se pueda pegar en un chat y abra exactamente la misma cola. */
interface Busqueda {
  estado?: string | string[];
  severidad?: string | string[];
  vencidos?: string;
  equipo?: string;
  desde?: string;
}

const lista = <T extends string>(
  valor: string | string[] | undefined,
  validos: readonly T[],
): T[] =>
  (Array.isArray(valor) ? valor : valor === undefined ? [] : [valor]).filter((v): v is T =>
    (validos as readonly string[]).includes(v),
  );

/** Traduce la URL a los filtros de `ops-api`, descartando lo que no sea un valor del contrato.
 * Descartar y no fallar es deliberado: un `?severidad=urgente` escrito a mano no debería dejar
 * al operador frente a una pantalla de error, sino frente a la cola sin ese filtro. */
export const filtrosDe = (busqueda: Busqueda): FiltrosDeLaCola => {
  const filtros: FiltrosDeLaCola = {};
  const estado = lista<EstadoDeCaso>(busqueda.estado, ESTADOS);
  const severidad = lista<Severidad>(busqueda.severidad, SEVERIDADES);
  if (estado.length) filtros.estado = estado;
  if (severidad.length) filtros.severidad = severidad;
  if (busqueda.vencidos === "true") filtros.vencidos = true;
  if (busqueda.equipo) filtros.equipo = busqueda.equipo;
  if (busqueda.desde) filtros.desde = busqueda.desde;
  return filtros;
};

export default async function Cola({ searchParams }: { searchParams: Promise<Busqueda> }) {
  const busqueda = await searchParams;
  const filtros = filtrosDe(busqueda);

  let token: string;
  try {
    token = await exigirToken();
  } catch {
    redirect("/entrar");
  }

  let pagina: Awaited<ReturnType<typeof cola>>;
  try {
    pagina = await cola(token, filtros);
  } catch (causa) {
    if (causa instanceof ErrorDeOps && causa.esDeSesion) redirect("/entrar");
    if (causa instanceof ErrorDeOps) {
      return (
        <>
          <Barra nombre={(await quien())?.name ?? null} />
          <main>
            <p className="aviso" role="alert">
              {enPantalla(causa.problema)}
              {causa.problema.peticion ? (
                <code className="peticion">{causa.problema.peticion}</code>
              ) : null}
            </p>
          </main>
        </>
      );
    }
    throw causa;
  }

  const siguiente = new URLSearchParams();
  for (const [clave, valor] of Object.entries(busqueda)) {
    if (clave === "desde") continue;
    for (const uno of Array.isArray(valor) ? valor : [valor]) {
      if (uno) siguiente.append(clave, uno);
    }
  }
  if (pagina.next) siguiente.set("desde", pagina.next);

  return (
    <>
      <Barra nombre={(await quien())?.name ?? null} />
      <main>
        <Filtros busqueda={busqueda} />

        {pagina.cases.length === 0 ? (
          <p className="vacio">
            No hay casos con estos filtros. Si la flota está andando, eso es lo que se quiere ver.
          </p>
        ) : (
          <table className="cola">
            <thead>
              <tr>
                <th>Severidad</th>
                <th>Abierto</th>
                <th>Plazo</th>
                <th>Estado</th>
                <th>Conductor</th>
                <th>Vehículo</th>
                <th>Eventos</th>
                <th>Quién</th>
              </tr>
            </thead>
            <tbody>
              {pagina.cases.map((caso) => (
                <Fila key={caso.id} caso={caso} />
              ))}
            </tbody>
          </table>
        )}

        {pagina.next ? (
          <p style={{ marginTop: "16px" }}>
            <Link href={`/casos?${siguiente.toString()}`}>Siguientes →</Link>
          </p>
        ) : null}
      </main>
    </>
  );
}

function Fila({ caso }: { caso: CasoEnLaCola }) {
  return (
    <tr className={`sev-${caso.severity}`}>
      <td>
        <Link href={`/casos/${caso.id}`} className="etiqueta">
          {SEVERIDAD_EN_PANTALLA[caso.severity]}
        </Link>
      </td>
      <td>
        <Momento cuando={caso.opened_at} />
      </td>
      <td className={caso.overdue ? "vencido" : undefined}>
        {caso.sla_due_at === null ? (
          <span className="tenue">sin plazo</span>
        ) : (
          <Momento cuando={caso.sla_due_at} />
        )}
      </td>
      <td className={caso.acknowledged_at !== null ? "atendido" : undefined}>
        {ESTADO_EN_PANTALLA[caso.state]}
      </td>
      <td>{caso.driver_name ?? <span className="tenue">{caso.driver_ref ?? "—"}</span>}</td>
      <td>{caso.plate ?? <span className="tenue">{caso.device_id ?? "—"}</span>}</td>
      <td>{caso.event_count}</td>
      <td>{caso.assigned_to ?? <span className="tenue">—</span>}</td>
    </tr>
  );
}
