// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
// Traces e métricas via OTLP/HTTP para o OpenTelemetry Collector (OTEL_EXPORTER_OTLP_ENDPOINT, OTEL_SERVICE_NAME).
import { OTLPMetricExporter } from "@opentelemetry/exporter-metrics-otlp-http";
import { OTLPTraceExporter } from "@opentelemetry/exporter-trace-otlp-http";
import { PeriodicExportingMetricReader } from "@opentelemetry/sdk-metrics";
import { NodeSDK } from "@opentelemetry/sdk-node";
import { BatchSpanProcessor } from "@opentelemetry/sdk-trace";
import { RequestMetricsProcessor } from "./lib/telemetry/request-metrics";

const sdk = new NodeSDK({
  metricReaders: [new PeriodicExportingMetricReader({ exporter: new OTLPMetricExporter() })],
  spanProcessors: [new RequestMetricsProcessor(), new BatchSpanProcessor({ exporter: new OTLPTraceExporter() })],
});
sdk.start();

process.once("SIGTERM", () => {
  void sdk.shutdown();
});
