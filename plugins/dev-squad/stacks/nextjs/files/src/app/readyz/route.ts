// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
import { connection } from "next/server";
import { failedReadinessChecks } from "@/lib/health";

/** Readiness: pronto para tráfego. 503 se uma dependência crítica (src/lib/health.ts) estiver fora. */
export async function GET(): Promise<Response> {
  await connection();
  const failed = await failedReadinessChecks();
  return Response.json(
    { status: failed.length === 0 ? "ok" : "unavailable", failed },
    { status: failed.length === 0 ? 200 : 503, headers: { "Cache-Control": "no-store" } },
  );
}
