import { SEVERIDAD_EN_PANTALLA } from "@/formato";
import { SEVERIDADES } from "@/ops/tipos";

/**
 * Los filtros de la cola, como un formulario `GET` y no como estado de la pantalla.
 *
 * Es un `<form method="get">` a propósito: el resultado queda en la URL, así que se puede
 * pegar en un chat, dejar abierto en una pestaña y recargar sin perderlo. Guardar el filtro en
 * el estado del cliente lo haría más fluido y lo volvería imposible de compartir, que en una
 * central donde alguien dice «mirá los críticos vencidos» es justo lo que hace falta.
 *
 * `desde` no se repite acá: cambiar un filtro vuelve al principio de la cola, porque la llave
 * de paginación es de una cola concreta y arrastrarla a otra lista no significa nada
 * (ADR 032).
 */
export function Filtros({
  busqueda,
}: {
  busqueda: { severidad?: string | string[]; vencidos?: string; equipo?: string };
}) {
  const marcadas = new Set(
    Array.isArray(busqueda.severidad)
      ? busqueda.severidad
      : busqueda.severidad
        ? [busqueda.severidad]
        : [],
  );

  return (
    <form
      method="get"
      style={{
        display: "flex",
        gap: "16px",
        alignItems: "flex-end",
        flexWrap: "wrap",
        marginBottom: "16px",
      }}
    >
      <fieldset style={{ border: "none", padding: 0, margin: 0, display: "flex", gap: "12px" }}>
        <legend className="tenue" style={{ fontSize: "0.75rem" }}>
          Severidad
        </legend>
        {SEVERIDADES.map((severidad) => (
          <label key={severidad} className={`sev-${severidad}`} style={{ margin: 0 }}>
            <input
              type="checkbox"
              name="severidad"
              value={severidad}
              defaultChecked={marcadas.has(severidad)}
              style={{ width: "auto", marginRight: "4px" }}
            />
            {SEVERIDAD_EN_PANTALLA[severidad]}
          </label>
        ))}
      </fieldset>

      <label style={{ margin: 0 }}>
        <input
          type="checkbox"
          name="vencidos"
          value="true"
          defaultChecked={busqueda.vencidos === "true"}
          style={{ width: "auto", marginRight: "4px" }}
        />
        Sólo vencidos
      </label>

      <label style={{ margin: 0, width: "16rem" }}>
        Equipo
        <input name="equipo" defaultValue={busqueda.equipo ?? ""} placeholder="dev_…" />
      </label>

      <button type="submit">Filtrar</button>
    </form>
  );
}
