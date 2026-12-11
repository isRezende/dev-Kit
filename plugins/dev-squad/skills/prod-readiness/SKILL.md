---
name: prod-readiness
description: Revisão de prontidão para produção de um serviço em qualquer stack (supply chain, runtime, resiliência, segurança, observabilidade, operação), executada pelo time. Use antes do primeiro deploy, de um go-live, ou quando o usuário perguntar se algo está pronto para produção.
---

# Production readiness review

Leia `.claude/stack.json`, `docs/product/brief.md` (NFRs) e o repositório. Distribua em paralelo: `sre-platform` (runtime, entrega, observabilidade), `security-engineer` (segurança e supply chain), `qa-engineer` (testes e carga), `data-engineer` (dados e migrações). Consolide cada item como ✅ (evidência arquivo:linha), ❌ (correção proposta) ou N/A.

## Supply chain e build
- [ ] Lockfile/wrapper commitado; versões pinadas; build reprodutível.
- [ ] SAST, SCA (o `audit` da stack), secret scan, IaC e licenças no CI, falhando o build (`security / *`).
- [ ] Actions fixadas por SHA completo (`security / pins` verde); imagens de ferramentas com versão fixa.
- [ ] SBOM gerado; imagem assinada quando aplicável.

## Runtime
- [ ] Imagem mínima, não-root, filesystem read-only, sem segredos em layers/variáveis de build.
- [ ] Requests/limits e configuração de memória coerente com o runtime (heap da JVM, GOMEMLIMIT, workers Python/Node).
- [ ] Graceful shutdown; probes de liveness/readiness distintas; config validada no boot.

## Resiliência e desempenho
- [ ] Timeouts em toda chamada remota; retries só em idempotentes com backoff+jitter; circuit breaker/bulkhead.
- [ ] Idempotência em escritas expostas a retry; rate limit e limite de payload.
- [ ] Evolução: check `evolution` verde (sem sunset vencido nem marcador de dívida órfão); token do Claude também nos Dependabot secrets; `team`/`costCenter` preenchidos nos values (custo por time no OpenCost).
- [ ] Rastreabilidade: `"enforce_tests": true` em `docs/product/requirements.json` e check `traceability` verde (todo requisito *must* com teste, SLO, carga ou evidência manual).
- [ ] Contratos (OpenAPI/AsyncAPI) versionados, `contract / *` verde e Schemathesis passando no `verify-staging`.
- [ ] `docs/quality/load.json` válido (`quality_gates.py --check`) com `target_rps` do pico do brief; `delivery / verify-staging` verde (smoke E2E, carga com thresholds dos SLOs, ZAP).
- [ ] Gate de cobertura ativo no `ci / <slug>`; contrato OpenAPI verificado no PR (`contract / *`) quando houver API pública.
- [ ] Migrações expand/contract rodando como hook do chart (`migrations.enabled`); a versão anterior funciona com o schema novo; rollback testado em staging.
- [ ] Chart em `deploy/helm/<slug>` com canary (`rollout.enabled`) e análise pelos SLOs ligada; `helm lint --strict` limpo.
- [ ] Pipeline usa a ServiceAccount `ci-deployer` (Role do namespace), não credencial de admin; plataforma (Prometheus Operator, Argo Rollouts, Pod Security restricted) aplicada pelo `infra.yml`.

## Segurança
- [ ] AuthN/AuthZ deny-by-default com testes negativos; threat model sem Altas/Críticas abertas.
- [ ] Headers, CORS restrito, TLS, criptografia em repouso para dados sensíveis; logs sem PII.

## Observabilidade e operação
- [ ] Logs JSON com trace id; métricas RED; traces OTel; dashboards.
- [ ] `docs/ops/slos.json` válido (`observability.py --check`), PrometheusRule e dashboard gerados, runbook por serviço.
- [ ] Alerta `...MetricAbsent` silencioso em staging (prova de que a instrumentação chega ao Prometheus).
- [ ] Roteamento de `routing: page` para o plantão e `ticket` para a fila; on-call definido; skill `incident` conhecida pelo time.

Finalize com veredito (pronto / pronto com ressalvas / não pronto) e os 3 bloqueadores prioritários.
