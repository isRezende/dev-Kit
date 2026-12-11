# Regras da stack: TypeScript/Node.js

- Node LTS ativa fixada em `.nvmrc`/`engines`; ESM; `tsconfig` com `strict`, `noUncheckedIndexedAccess`, `exactOptionalPropertyTypes`, `noImplicitOverride`. Sem `any` (use `unknown` + narrowing).
- Validação em runtime na borda (Zod/TypeBox) para todo input externo e variáveis de ambiente; tipos derivados do schema.
- Event loop: nada CPU-bound no request path (worker_threads/fila); toda chamada externa com `AbortSignal.timeout()`; limites de payload.
- Erros: classes de erro de domínio; handler central → RFC 9457; nunca vazar stack trace; trate `unhandledRejection`/`uncaughtException` encerrando o processo.
- Dados: queries parametrizadas (Drizzle/Prisma/Kysely); migrações versionadas; pool limitado.
- Supply chain: lockfile commitado, `npm ci`/`pnpm install --frozen-lockfile`, `ignore-scripts=true`, versões exatas; justificar toda dependência nova (tamanho, manutenção, permissões).
- Segurança HTTP: helmet/headers, CORS restrito, rate limit, cookies `HttpOnly; Secure; SameSite`.
- Logs: pino JSON com redaction de campos sensíveis; OpenTelemetry.
- Testes: Vitest; supertest/fastify.inject para HTTP; testcontainers para integração; Biome para lint/format.

## Observabilidade
- `@opentelemetry/sdk-node` + `@opentelemetry/auto-instrumentations-node`, carregado antes da aplicação (`--import`).
- Defina `OTEL_SEMCONV_STABILITY_OPT_IN=http` enquanto a instrumentação não usar por padrão as convenções estáveis: sem isso, a duração sai em milissegundos com outro nome e o SLO não casa.
- Logs: pino JSON com instrumentação OTel para injetar `trace_id`.
- Em todo serviço: `OTEL_SERVICE_NAME=<slug da stack>` (o mesmo nome do Deployment e de `docs/ops/slos.json`) e `OTEL_EXPORTER_OTLP_ENDPOINT` apontando para o OpenTelemetry Collector do cluster.
- O SLO depende do histograma `http.server.request.duration` (segundos, labels `http.route` e `http.response.status_code`), que chega ao Prometheus como `http_server_request_duration_seconds`. Não troque a unidade nem os buckets sem atualizar `metrics.buckets`.
- Logs em JSON com `trace_id`/`span_id` para correlacionar com traces; nunca registre PII ou segredos.

## Gate de cobertura
O CI roda o comando `coverage` de `.claude/stack.json` e falha abaixo do mínimo definido no bootstrap (`--coverage-min`, padrão 80% de linhas). Rode o mesmo comando localmente antes do PR. Se precisar baixar o mínimo, registre o motivo num ADR: cobertura não é meta de qualidade, é alarme contra código novo sem teste.
Ferramenta: Vitest com provider v8 (`@vitest/coverage-v8` como devDependency).

## Health e deploy no Kubernetes
Exponha `/livez` (processo vivo) e `/readyz` (dependências críticas acessíveis; falha durante o shutdown). Porta padrão do chart: 8080 (`containerPort`). O container roda com UID numérico, filesystem read-only e `/tmp` gravável; não escreva fora de `/tmp`.

## Migrações
node-pg-migrate, Drizzle Kit ou `prisma migrate deploy`, por script compilado (`node dist/migrate.js`). Toda migração é compatível com a versão anterior (expand/contract): o chart roda a migração como hook antes do canary, e durante o canary e no rollback a versão antiga convive com o schema novo.
