# Regras da stack: Python

- Python 3.12+; `uv` para ambiente e lock (`uv.lock` commitado); `pyproject.toml` único; layout `src/`.
- Type hints completos; `mypy --strict` (ou pyright strict) limpo; `ruff` para lint/format.
- Modelos imutáveis: `@dataclass(frozen=True, slots=True)` ou Pydantic v2 `frozen`; config via `pydantic-settings` validada no boot.
- Async ponta a ponta ou síncrono — nunca misturar bloqueio no event loop; CPU-bound em processos (ProcessPool/Celery/arq) ou extensão nativa.
- Erros: exceções de domínio específicas; nunca `except Exception: pass`; `raise ... from err`.
- Dados: SQLAlchemy 2 (estilo 2.0) ou SQL parametrizado; Alembic com migrações revisadas; nunca f-string em SQL.
- Segurança: sem `pickle`/`yaml.load`/`eval` em dados externos; `secrets` para tokens; `httpx` com timeout explícito; `pip-audit` no CI.
- Pipelines de dados: jobs idempotentes e reprocessáveis, particionamento por data, schemas validados (Pandera/Pydantic) na entrada.
- Testes: pytest + hypothesis; testcontainers-python para integração; cobertura com gate no CI.

## Observabilidade
- `opentelemetry-distro` + `opentelemetry-exporter-otlp` com `opentelemetry-instrument` no entrypoint, ou instrumentação explícita (`opentelemetry-instrumentation-fastapi`, `-httpx`, `-sqlalchemy`).
- Confira que a versão da instrumentação emite as convenções HTTP estáveis (`http.server.request.duration` em segundos).
- Em todo serviço: `OTEL_SERVICE_NAME=<slug da stack>` (o mesmo nome do Deployment e de `docs/ops/slos.json`) e `OTEL_EXPORTER_OTLP_ENDPOINT` apontando para o OpenTelemetry Collector do cluster.
- O SLO depende do histograma `http.server.request.duration` (segundos, labels `http.route` e `http.response.status_code`), que chega ao Prometheus como `http_server_request_duration_seconds`. Não troque a unidade nem os buckets sem atualizar `metrics.buckets`.
- Logs em JSON com `trace_id`/`span_id` para correlacionar com traces; nunca registre PII ou segredos.

## Gate de cobertura
O CI roda o comando `coverage` de `.claude/stack.json` e falha abaixo do mínimo definido no bootstrap (`--coverage-min`, padrão 80% de linhas). Rode o mesmo comando localmente antes do PR. Se precisar baixar o mínimo, registre o motivo num ADR: cobertura não é meta de qualidade, é alarme contra código novo sem teste.
Ferramenta: `pytest-cov` (dependência de desenvolvimento).

## Health e deploy no Kubernetes
Exponha `/livez` (processo vivo) e `/readyz` (dependências críticas acessíveis; falha durante o shutdown). Porta padrão do chart: 8080 (`containerPort`). O container roda com UID numérico, filesystem read-only e `/tmp` gravável; não escreva fora de `/tmp`.

## Migrações
Alembic (`python -m alembic upgrade head`); nunca `Base.metadata.create_all` em produção. Toda migração é compatível com a versão anterior (expand/contract): o chart roda a migração como hook antes do canary, e durante o canary e no rollback a versão antiga convive com o schema novo.
