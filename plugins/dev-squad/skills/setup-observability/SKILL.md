---
name: setup-observability
description: Define SLOs a partir dos requisitos e gera observabilidade como código para Kubernetes + Prometheus — alertas multi-janela por burn rate, dashboards Grafana e runbooks por serviço — e confere a instrumentação OpenTelemetry da stack. Use antes do primeiro deploy em produção, quando pedirem SLO, SLI, alertas, monitoramento, dashboard ou runbook, ou quando um requisito de latência/disponibilidade mudar.
argument-hint: "[serviço]"
---

# Setup de observabilidade

Script: `${CLAUDE_PLUGIN_ROOT}/scripts/observability.py` (schema de `docs/ops/slos.json` no docstring). Conduza com o agente `sre-platform`.

## 1. SLOs a partir do brief
Leia `docs/product/brief.md` (latência, disponibilidade, RPO/RTO) e `.claude/stack.json` (serviços = `slug` de cada stack com Dockerfile). Proponha para cada serviço:
- **Disponibilidade** (5xx ÷ total): parta do requisito; se não houver, proponha 99,5% e justifique.
- **Latência** por rota crítica: o limite **precisa ser um limite de bucket** do histograma (padrão OTel: 0.005, 0.01, 0.025, 0.05, 0.075, 0.1, 0.25, 0.5, 0.75, 1, 2.5, 5, 7.5, 10 s). Se o requisito for 150 ms, ofereça: usar 0.1 s (mais rígido) ou 0.25 s, ou configurar buckets próprios (View do OpenTelemetry) incluindo 0.15 e listá-los em `metrics.buckets`.
- Objetivos realistas: 100% é proibido (não deixa error budget). Mostre o budget em minutos por mês: 99,9% ≈ 43 min.
Mostre a tabela de SLOs e espere aprovação.

## 2. Gere e valide
Escreva `docs/ops/slos.json`, depois:
```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/observability.py" --dir . --check
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/observability.py" --dir . --json
```
Arquivos: `deploy/observability/<serviço>-slo-rules.yaml` (PrometheusRule), `deploy/observability/<serviço>-dashboard.yaml` (ConfigMap do Grafana) e `docs/ops/runbooks/<serviço>.md`. O `deploy/deploy.sh` aplica `deploy/observability/` no namespace antes de cada rollout.

## 3. Instrumentação (sem ela os alertas ficam cegos)
Confira no código a seção **Observabilidade** de `.claude/stacks/<id>.md`: a métrica `http.server.request.duration` (OTel, em segundos) precisa ser exportada com `service.name` igual ao nome do serviço e chegar ao Prometheus como `http_server_request_duration_seconds` com label `job="<serviço>"` (ou ajuste `selector`). Se faltar, crie uma tarefa para o `senior-engineer`.

## 4. Pré-requisitos do cluster (informe, não instale)
kube-prometheus-stack (Prometheus Operator + Grafana com sidecar de dashboards), com `ruleSelector` casando `prometheus_rule_labels` (padrão `release: kube-prometheus-stack`) e um OpenTelemetry Collector exportando para o Prometheus. O roteamento de `routing: page` (plantão) e `routing: ticket` (fila) é configurado no Alertmanager do time.

## 5. Fechamento
Sugira o commit (`feat(ops): SLOs, alertas e runbooks`). Lembre que o alerta `...MetricAbsent` é o primeiro a observar depois do deploy: se ele disparar, a instrumentação não está chegando.
