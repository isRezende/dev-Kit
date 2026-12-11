// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
import { afterEach, describe, expect, it, vi } from "vitest";
import { clearReadinessChecks, registerReadinessCheck } from "@/lib/health";
import { GET as livez } from "../livez/route";
import { GET as readyz } from "./route";

vi.mock("next/server", () => ({ connection: vi.fn(async () => undefined) }));

describe("health", () => {
  afterEach(() => clearReadinessChecks());

  it("livez responde ok sem cache", async () => {
    const res = await livez();
    expect(res.status).toBe(200);
    expect(res.headers.get("Cache-Control")).toBe("no-store");
  });

  it("readyz fica 503 e lista a dependência que falhou", async () => {
    registerReadinessCheck("api", async () => {
      throw new Error("fora");
    });
    registerReadinessCheck("cache", async () => undefined);
    const res = await readyz();
    expect(res.status).toBe(503);
    expect(await res.json()).toEqual({ status: "unavailable", failed: ["api"] });
  });

  it("readyz ok sem dependências pendentes", async () => {
    expect((await readyz()).status).toBe(200);
  });
});
