// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
import { connection } from "next/server";

/** Liveness: o processo responde. Não verifique dependências aqui (reinício não conserta banco fora). */
export async function GET(): Promise<Response> {
  await connection();
  return Response.json({ status: "ok" }, { headers: { "Cache-Control": "no-store" } });
}
