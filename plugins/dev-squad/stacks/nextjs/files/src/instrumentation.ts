// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
export async function register(): Promise<void> {
  // O SDK do OpenTelemetry só roda no runtime Node.js (não no edge) e só com um coletor configurado.
  if (process.env.NEXT_RUNTIME === "nodejs" && process.env.OTEL_EXPORTER_OTLP_ENDPOINT) {
    await import("./instrumentation.node");
  }
}
