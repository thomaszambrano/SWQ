import { redirect } from "next/navigation";

import { token } from "@/ops/sesion";

import { Puerta } from "./Puerta";

export const metadata = { title: "Entrar · SWQ" };

/**
 * La única pantalla sin sesión, que es la misma asimetría de `ops-api`: `POST /v1/sesion` es
 * el único endpoint sin autenticar, porque pedir sesión para pedir sesión no deja entrar a
 * nadie (ADR 034).
 */
export default async function Entrar() {
  if ((await token()) !== null) redirect("/casos");
  return <Puerta />;
}
