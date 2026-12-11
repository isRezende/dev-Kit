---
name: quality-gates
description: Configura os gates de qualidade que barram regressão antes da produção — roteiro k6 (smoke E2E + carga com thresholds derivados dos SLOs), DAST com ZAP em staging, contrato OpenAPI no PR e gate de cobertura — e confere se os de segurança (IaC, licenças, actions fixadas por SHA) estão no CI. Use antes do primeiro deploy em staging/produção, quando pedirem teste de carga, performance, E2E, DAST, contrato de API ou cobertura, ou quando um NFR de volume/latência mudar.
argument-hint: "[slug]"
---

# Gates de qualidade

Script: `${CLAUDE_PLUGIN_ROOT}/scripts/quality_gates.py` (schema de `docs/quality/load.json` no docstring). Conduza com o agente `qa-engineer`; `sre-platform` revisa os números de carga.

Pré-requisito: `docs/ops/slos.json` válido (skill `setup-observability`). Os thresholds de carga **não são inventados aqui**: saem dos mesmos SLOs que geram os alertas, para o gate e o alerta nunca discordarem.

## 1. Roteiro de carga a partir do brief
Leia `docs/product/brief.md` (volume de pico, sazonalidade, fluxos críticos), `docs/ops/slos.json` e as specs OpenAPI do repositório. Para cada serviço com Dockerfile (`slug` em `.claude/stack.json`), proponha:
- `target_rps`: o pico do brief, não a média. Sem número no brief, pergunte; não chute.
- `requests`: os fluxos críticos com peso proporcional ao tráfego real, `expect` com o status de sucesso e `route` igual ao template da rota no OpenTelemetry (`http_route`, ex.: `/v1/pagamentos/{id}`), para casar com o SLO de latência da rota.
- Requisições de escrita precisam ser seguras de repetir em staging (idempotency key, dados sintéticos, limpeza). Nunca dados reais.
Mostre a tabela (requisição, peso, status esperado, threshold que se aplica) e espere aprovação.

## 2. Gere e valide
Escreva `docs/quality/load.json`, depois:
```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/quality_gates.py" --dir . --check
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/quality_gates.py" --dir .
```
Gera `tests/load/<slug>.js` (gerenciado) e `.zap/rules.tsv` (criado uma vez; é do time). Se o k6 estiver instalado, rode o smoke contra o ambiente local: `k6 run -e BASE_URL=http://localhost:<porta> -e K6_PROFILE=smoke tests/load/<slug>.js`.

## 3. O que roda onde
| Gate | Onde | Falha quando |
|---|---|---|
| Cobertura de linhas | `ci / <slug>` (PR) | abaixo de `--coverage-min` do bootstrap (padrão 80%) |
| Contrato OpenAPI | `contract / <dir>` (PR; gerado pelo `setup-github` se houver `openapi.yaml`) | mudança incompatível nível ERR do oasdiff |
| IaC, licenças, pins | `security / iac`, `security / licenses`, `security / pins` (PR) | misconfig HIGH/CRITICAL; licença forbidden/restricted; action sem SHA |
| Smoke E2E + carga | `delivery / verify-staging` (após deploy em staging) | checagem falha; threshold do SLO estourado |
| DAST (ZAP baseline) | `delivery / verify-staging` | regra marcada FAIL em `.zap/rules.tsv` |
| CVE + licença na imagem | `delivery / build` | HIGH/CRITICAL corrigível; licença forbidden/restricted |

Produção depende de `verify-staging`: sem roteiro de carga ou sem `STAGING_URL`, a promoção para.

## 4. Configuração no GitHub (informe; não cole segredos no chat)
- Variável `STAGING_URL`: URL base do staging (HTTPS; o ZAP cobra HSTS).
- Secret `STAGING_TOKEN` (opcional): token de teste para rotas autenticadas; chega ao k6 como `K6_AUTH_TOKEN`.
- Rode `setup-github` de novo para regenerar `delivery.yml`/`contract.yml` e o ruleset com os checks novos.

## 5. Exceções
Toda exceção é versionada com motivo: `.trivyignore` (IaC), `trivy.yaml` seção `license` (licenças), `.zap/rules.tsv` (DAST), ADR (baixar cobertura ou aceitar quebra de contrato com nova versão de API). Nunca desligue o gate.

## 6. Fechamento
Sugira o commit (`test(quality): gates de carga, DAST e contrato`) e lembre que o primeiro `verify-staging` vermelho geralmente é configuração (URL, token, HSTS), não a aplicação: leia o log do passo antes de mexer em threshold.
