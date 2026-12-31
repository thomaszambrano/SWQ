import { redirect } from "next/navigation";

import { Barra } from "@/componentes/Barra";
import { cifra, duracion, porcentaje, reloj } from "@/formato";
import { type FiltrosDeIndicadores, indicadores as pedirIndicadores } from "@/ops/cliente";
import { ErrorDeOps, enPantalla } from "@/ops/errores";
import { exigirToken, quien } from "@/ops/sesion";
import type { Agrupacion, Indicador } from "@/ops/tipos";

export const metadata = { title: "Indicadores · SWQ" };
export const dynamic = "force-dynamic";

const AGRUPACIONES: Agrupacion[] = ["flota", "conductor", "equipo"];

/**
 * Las ventanas que se pueden pedir, en días.
 *
 * Son un desplegable y no dos campos de fecha, y la razón no es simplicidad: un
 * `<input type="datetime-local">` devuelve «2026-12-01T00:00» **sin zona**, y un instante sin
 * zona no es una pregunta completa. Acá son las cinco de la tarde cuando en UTC son las diez
 * de la noche, así que mandarlo tal cual mediría una ventana corrida cinco horas sin que nada
 * se vea roto. `ops-api` lo rechaza con un 422 en vez de adivinar, y esta pantalla no lo
 * manda: calcula los dos extremos en el servidor y los manda con `Z`.
 */
const VENTANAS: { dias: number; dicho: string }[] = [
  { dias: 1, dicho: "Últimas 24 horas" },
  { dias: 7, dicho: "Últimos 7 días" },
  { dias: 30, dicho: "Últimos 30 días" },
  { dias: 90, dicho: "Últimos 90 días" },
];

const DIAS_POR_OMISION = 7;
const MS_POR_DIA = 24 * 60 * 60 * 1000;

const COLUMNA_DE_LA_LLAVE: Record<Agrupacion, string> = {
  flota: "Flota",
  conductor: "Conductor",
  equipo: "Equipo",
};

/**
 * Los tres números con los que se decide si esto sirve.
 *
 * La pantalla es una tabla y no un tablero de gráficos, y es a propósito: lo que hay que poder
 * hacer acá es comparar filas —este conductor contra aquél, esta semana contra la anterior— y
 * para eso una tabla de números alineados gana. El gráfico entra cuando haya varias semanas
 * que poner en una línea, no antes: con una sola ventana, un gráfico es un número con adornos.
 *
 * Cada raya de esta tabla es un `null` de `ops-api`, y significa «no se midió», no «cero»
 * (ADR 016 y 036). Es la diferencia entre una flota que viene bien y una flota a la que nadie
 * le está mirando la cara.
 */
export default async function Indicadores({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const busqueda = await searchParams;
  const uno = (clave: string): string | undefined => {
    const valor = busqueda[clave];
    const texto = Array.isArray(valor) ? valor[0] : valor;
    return texto === undefined || texto === "" ? undefined : texto;
  };

  const agrupar = (AGRUPACIONES as string[]).includes(uno("agrupar") ?? "")
    ? (uno("agrupar") as Agrupacion)
    : "flota";
  const pedidos = Number(uno("dias"));
  const dias = VENTANAS.some((v) => v.dias === pedidos) ? pedidos : DIAS_POR_OMISION;
  const equipo = uno("equipo");
  const fin = new Date();
  const filtros: FiltrosDeIndicadores = {
    agrupar,
    desde: new Date(fin.getTime() - dias * MS_POR_DIA).toISOString(),
    hasta: fin.toISOString(),
  };
  if (equipo) filtros.equipo = equipo;

  let token: string;
  try {
    token = await exigirToken();
  } catch {
    redirect("/entrar");
  }

  const nombre = (await quien())?.name ?? null;

  let datos: Awaited<ReturnType<typeof pedirIndicadores>>;
  try {
    datos = await pedirIndicadores(token, filtros);
  } catch (causa) {
    if (causa instanceof ErrorDeOps && causa.esDeSesion) redirect("/entrar");
    if (causa instanceof ErrorDeOps) {
      return (
        <>
          <Barra nombre={nombre} />
          <main>
            <Controles agrupar={agrupar} dias={dias} equipo={equipo} />
            <p className="aviso" role="alert">
              {enPantalla(causa.problema)}
            </p>
          </main>
        </>
      );
    }
    throw causa;
  }

  return (
    <>
      <Barra nombre={nombre} />
      <main>
        <Controles agrupar={agrupar} dias={dias} equipo={equipo} />

        <p className="tenue" style={{ fontSize: "0.85rem" }}>
          Turnos que empezaron entre {reloj(datos.window.start)} y {reloj(datos.window.end)}. Un
          turno cuenta entero en la ventana en la que empezó (ADR 036).
        </p>

        {datos.rows.length === 0 ? (
          <p className="vacio">No hubo turnos en esa ventana.</p>
        ) : (
          <table className="cola">
            <thead>
              <tr>
                <th>{COLUMNA_DE_LA_LLAVE[datos.group_by]}</th>
                <th>Turnos</th>
                <th>km</th>
                <th>km mirados</th>
                <th>Cobertura</th>
                <th>Incidentes</th>
                <th>Por 1.000 km</th>
                <th>Casos</th>
                <th>Sin atender</th>
                <th>Respuesta p50</th>
                <th>Respuesta p90</th>
                <th>Confirmados</th>
                <th>Tasa</th>
              </tr>
            </thead>
            <tbody>
              {datos.rows.map((fila) => (
                <Fila key={fila.key} fila={fila} />
              ))}
            </tbody>
          </table>
        )}
      </main>
    </>
  );
}

function Fila({ fila }: { fila: Indicador }) {
  const sinAtender = fila.attention.unattended;
  return (
    <tr>
      <td>
        {fila.label ?? (
          <span className={fila.key === "sin-conductor" ? "vencido" : undefined}>{fila.key}</span>
        )}
      </td>
      <td>{fila.monitoring.shifts}</td>
      <td>{cifra(fila.monitoring.distance_km, 0)}</td>
      <td>{cifra(fila.monitoring.monitored_km, 0)}</td>
      <td>{porcentaje(fila.monitoring.coverage)}</td>
      <td>
        {fila.detection.incidents}
        <span className="tenue" style={{ fontSize: "0.75rem" }}>
          {" "}
          ({fila.detection.drowsiness}/{fila.detection.distraction})
        </span>
      </td>
      <td>
        <strong>{cifra(fila.detection.per_1000km, 2)}</strong>
      </td>
      <td>{fila.attention.cases}</td>
      <td className={sinAtender > 0 ? "vencido" : undefined}>{sinAtender}</td>
      <td>{fila.attention.p50_s === null ? "—" : duracion(fila.attention.p50_s)}</td>
      <td>{fila.attention.p90_s === null ? "—" : duracion(fila.attention.p90_s)}</td>
      <td>
        {fila.confirmation.confirmed_true}
        <span className="tenue" style={{ fontSize: "0.75rem" }}>
          {" "}
          de {fila.confirmation.confirmed_true + fila.confirmation.false_alarm}
        </span>
      </td>
      <td>{porcentaje(fila.confirmation.rate)}</td>
    </tr>
  );
}

function Controles({
  agrupar,
  dias,
  equipo,
}: {
  agrupar: Agrupacion;
  dias: number;
  equipo?: string;
}) {
  return (
    <form
      method="get"
      style={{
        display: "flex",
        gap: "16px",
        alignItems: "flex-end",
        flexWrap: "wrap",
        marginBottom: "8px",
      }}
    >
      <label style={{ margin: 0 }}>
        Agrupar por
        <select name="agrupar" defaultValue={agrupar}>
          {AGRUPACIONES.map((una) => (
            <option key={una} value={una}>
              {COLUMNA_DE_LA_LLAVE[una]}
            </option>
          ))}
        </select>
      </label>
      <label style={{ margin: 0 }}>
        Ventana
        <select name="dias" defaultValue={String(dias)}>
          {VENTANAS.map((ventana) => (
            <option key={ventana.dias} value={ventana.dias}>
              {ventana.dicho}
            </option>
          ))}
        </select>
      </label>
      <label style={{ margin: 0, width: "16rem" }}>
        Equipo
        <input name="equipo" defaultValue={equipo ?? ""} placeholder="dev_…" />
      </label>
      <button type="submit">Calcular</button>
    </form>
  );
}
