// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
import { metrics } from "@opentelemetry/api";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RequestMetricsProcessor, requestAttributes, SLO_BUCKETS, UNMATCHED_ROUTE } from "./request-metrics";

describe("requestAttributes", () => {
  it("usa a rota do App Router e converte as convenções antigas do Next", () => {
    expect(requestAttributes({ "http.method": "POST", "http.route": "/pedidos/[id]", "http.status_code": 201 })).toEqual({
      "http.request.method": "POST",
      "http.route": "/pedidos/[id]",
      "http.response.status_code": 201,
    });
  });

  it("agrupa URLs sem rota (404) num valor fixo", () => {
    expect(requestAttributes({ "http.method": "GET", "http.status_code": 404 })["http.route"]).toBe(UNMATCHED_ROUTE);
  });
});

describe("RequestMetricsProcessor", () => {
  afterEach(() => vi.restoreAllMocks());

  it("registra a duração em segundos só para o span raiz da requisição", () => {
    const record = vi.fn();
    const createHistogram = vi.fn(() => ({ record }));
    vi.spyOn(metrics, "getMeter").mockReturnValue({ createHistogram } as never);
    const processor = new RequestMetricsProcessor();
    const span = (type: string) =>
      ({ attributes: { "next.span_type": type, "http.route": "/", "http.status_code": 200 }, duration: [0, 250_000_000] }) as never;

    processor.onEnd(span("AppRender.getBodyResult"));
    processor.onEnd(span("BaseServer.handleRequest"));

    expect(createHistogram).toHaveBeenCalledWith("http.server.request.duration", expect.objectContaining({
      unit: "s",
      advice: { explicitBucketBoundaries: SLO_BUCKETS },
    }));
    expect(record).toHaveBeenCalledTimes(1);
    expect(record).toHaveBeenCalledWith(0.25, {
      "http.request.method": "GET",
      "http.route": "/",
      "http.response.status_code": 200,
    });
  });
});
