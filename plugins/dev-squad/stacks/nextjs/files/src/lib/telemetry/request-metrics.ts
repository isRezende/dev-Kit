// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
// Métrica de SLO para Next.js: o servidor do Next já carregou o módulo `http` quando a instrumentação roda,
// então a instrumentação HTTP do OpenTelemetry não vê as requisições. Este SpanProcessor converte o span raiz
// do Next (BaseServer.handleRequest) no histograma `http.server.request.duration` (segundos, mesmos buckets
// do docs/ops/slos.json), com `http.route` do App Router — o que os alertas e a análise do canary esperam.
import { type Attributes, type Histogram, metrics } from "@opentelemetry/api";
import type { ReadableSpan, SpanProcessor } from "@opentelemetry/sdk-trace";

export const SLO_BUCKETS = [0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10];
const ROOT_SPAN_TYPE = "BaseServer.handleRequest";
/** Rota sem correspondência (404 de URL desconhecida): um valor fixo evita cardinalidade explosiva. */
export const UNMATCHED_ROUTE = "unmatched";

export function requestAttributes(attrs: Attributes): Attributes {
  const route = attrs["http.route"] ?? attrs["next.route"];
  return {
    "http.request.method": String(attrs["http.request.method"] ?? attrs["http.method"] ?? "GET"),
    "http.route": typeof route === "string" && route.length > 0 ? route : UNMATCHED_ROUTE,
    "http.response.status_code": Number(attrs["http.response.status_code"] ?? attrs["http.status_code"] ?? 0),
  };
}

export class RequestMetricsProcessor implements SpanProcessor {
  private histogram: Histogram | undefined;

  onStart(): void {}

  onEnd(span: ReadableSpan): void {
    if (span.attributes["next.span_type"] !== ROOT_SPAN_TYPE) return;
    // Criado no primeiro uso: no construtor o MeterProvider global ainda não foi registrado pelo SDK.
    this.histogram ??= metrics.getMeter("dev-squad-next").createHistogram("http.server.request.duration", {
      unit: "s",
      description: "Duração das requisições HTTP atendidas pelo Next.js.",
      advice: { explicitBucketBoundaries: SLO_BUCKETS },
    });
    const [seconds, nanos] = span.duration;
    this.histogram.record(seconds + nanos / 1e9, requestAttributes(span.attributes));
  }

  forceFlush(): Promise<void> {
    return Promise.resolve();
  }

  shutdown(): Promise<void> {
    return Promise.resolve();
  }
}
