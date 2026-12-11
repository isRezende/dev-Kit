# Regras da stack: Go

- Versão via `go.mod` (`go` + `toolchain`). Layout: `cmd/<bin>`, `internal/` para tudo que não é API pública. Sem `pkg/` por padrão.
- `context.Context` é o primeiro parâmetro de toda operação com I/O; respeite cancelamento/deadline. Nunca guarde context em struct.
- Erros: `fmt.Errorf("...: %w", err)`, sentinelas/tipos com `errors.Is/As`; sem `panic` em fluxo normal. Logue OU retorne, nunca os dois.
- Concorrência: toda goroutine tem dono e condição de término (`errgroup`); canais com dono claro; limite paralelismo (semáforo/worker pool). Testes sempre com `-race`.
- HTTP: `http.Server` com `ReadHeaderTimeout`, `ReadTimeout`, `WriteTimeout`, `IdleTimeout`; clientes com `Timeout`; `MaxBytesReader` em bodies; graceful shutdown com `signal.NotifyContext`.
- Dados: `pgx` + `sqlc` (SQL tipado), queries parametrizadas, `defer rows.Close()` e checagem de `rows.Err()`.
- Logs: `log/slog` JSON; métricas/traces com OpenTelemetry.
- Interfaces pequenas definidas no consumidor; aceite interfaces, retorne structs. Sem estado global mutável.
- Testes: table-driven, `t.Parallel()` quando seguro, fuzzing (`go test -fuzz`) em parsers; integração com testcontainers-go.
- Segurança: `govulncheck` no CI, `gosec` via golangci-lint, `crypto/rand` para tokens, `html/template` para HTML.

## Observabilidade
- HTTP: envolva o handler com `otelhttp.NewHandler` (`go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp`); clientes com `otelhttp.NewTransport`.
- Exportação OTLP (`otlpmetricgrpc`/`otlptracegrpc`) configurada no `main`, com `Shutdown` no graceful shutdown para não perder dados.
- Logs: `log/slog` JSON com a bridge `otelslog`.
- Em todo serviço: `OTEL_SERVICE_NAME=<slug da stack>` (o mesmo nome do Deployment e de `docs/ops/slos.json`) e `OTEL_EXPORTER_OTLP_ENDPOINT` apontando para o OpenTelemetry Collector do cluster.
- O SLO depende do histograma `http.server.request.duration` (segundos, labels `http.route` e `http.response.status_code`), que chega ao Prometheus como `http_server_request_duration_seconds`. Não troque a unidade nem os buckets sem atualizar `metrics.buckets`.
- Logs em JSON com `trace_id`/`span_id` para correlacionar com traces; nunca registre PII ou segredos.

## Gate de cobertura
O CI roda o comando `coverage` de `.claude/stack.json` e falha abaixo do mínimo definido no bootstrap (`--coverage-min`, padrão 80% de linhas). Rode o mesmo comando localmente antes do PR. Se precisar baixar o mínimo, registre o motivo num ADR: cobertura não é meta de qualidade, é alarme contra código novo sem teste.

## Health e deploy no Kubernetes
Exponha `/livez` (processo vivo, sem checar dependências) e `/readyz` (pronto para tráfego: dependências críticas acessíveis; falha durante o shutdown). Porta padrão do chart: 8080 (`containerPort`). O container roda com UID numérico, filesystem read-only e `/tmp` gravável; não escreva fora de `/tmp`.

## Migrações
golang-migrate ou Atlas embutidos no binário (`/app migrate up`), migrações em `migrations/` com `embed.FS`. Toda migração é compatível com a versão anterior (expand/contract): o chart roda a migração como hook antes do canary, e durante o canary e no rollback a versão antiga convive com o schema novo.
