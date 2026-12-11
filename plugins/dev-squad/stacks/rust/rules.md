# Regras da stack: Rust

- Toolchain fixado em `rust-toolchain.toml`; edition 2024; `Cargo.lock` commitado para binários; builds com `--locked`.
- Erros: `thiserror` em bibliotecas, `anyhow` só na borda de binários; sem `unwrap()`/`expect()` fora de testes e invariantes documentadas; `clippy -D warnings` obrigatório.
- `unsafe` proibido salvo justificativa em ADR + comentário `// SAFETY:` + teste com Miri quando aplicável. `#![forbid(unsafe_code)]` por padrão.
- Async: tokio; nunca bloquear o runtime (use `spawn_blocking`); timeouts com `tokio::time::timeout`; cancelamento seguro em `select!`.
- Tipos: newtypes para IDs/valores de domínio, `#[non_exhaustive]` em enums públicos, parse-don't-validate na borda (`serde` com `deny_unknown_fields` em entradas externas).
- HTTP (axum/tower): limites de body, timeout, concurrency limit e rate limit como layers; `tracing` + OpenTelemetry.
- Dados: `sqlx` com queries checadas em compile time e migrações versionadas.
- Supply chain: `cargo audit` no CI; avalie `cargo deny` (licenças/fontes); minimize features padrão de crates.
- Testes: unitários no módulo, integração em `tests/`, property-based (`proptest`) em parsers e lógica de domínio.

## Observabilidade
- `tracing` + `tracing-opentelemetry` + `opentelemetry-otlp` para traces e logs correlacionados.
- Métricas HTTP: um layer `tower` que registre o histograma `http.server.request.duration` em **segundos**, com `http.route` (padrão da rota, nunca o path com IDs) e `http.response.status_code`. Use um crate de instrumentação OTel para axum/tower ou ~30 linhas próprias, com teste.
- Em todo serviço: `OTEL_SERVICE_NAME=<slug da stack>` (o mesmo nome do Deployment e de `docs/ops/slos.json`) e `OTEL_EXPORTER_OTLP_ENDPOINT` apontando para o OpenTelemetry Collector do cluster.
- O SLO depende do histograma `http.server.request.duration` (segundos, labels `http.route` e `http.response.status_code`), que chega ao Prometheus como `http_server_request_duration_seconds`. Não troque a unidade nem os buckets sem atualizar `metrics.buckets`.
- Logs em JSON com `trace_id`/`span_id` para correlacionar com traces; nunca registre PII ou segredos.

## Gate de cobertura
O CI roda o comando `coverage` de `.claude/stack.json` e falha abaixo do mínimo definido no bootstrap (`--coverage-min`, padrão 80% de linhas). Rode o mesmo comando localmente antes do PR. Se precisar baixar o mínimo, registre o motivo num ADR: cobertura não é meta de qualidade, é alarme contra código novo sem teste.
Ferramenta: `cargo-llvm-cov` (precisa do componente `llvm-tools-preview`).

## Health e deploy no Kubernetes
Exponha `/livez` (processo vivo) e `/readyz` (dependências críticas acessíveis; falha durante o shutdown). Porta padrão do chart: 8080 (`containerPort`). O container roda com UID numérico, filesystem read-only e `/tmp` gravável; não escreva fora de `/tmp`.

## Migrações
`sqlx::migrate!` ou refinery embutidos no binário, executados por subcomando (`/app migrate`). Toda migração é compatível com a versão anterior (expand/contract): o chart roda a migração como hook antes do canary, e durante o canary e no rollback a versão antiga convive com o schema novo.
