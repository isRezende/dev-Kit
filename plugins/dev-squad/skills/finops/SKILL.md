---
name: finops
description: Custo de infraestrutura por serviço e por time no Kubernetes com OpenCost, rightsizing a partir do uso real (requests vs. p95 de uso), e custo como critério de arquitetura e de revisão. Use quando perguntarem quanto um serviço custa, como reduzir custo, rightsizing, requests/limits, orçamento de nuvem, ou ao avaliar uma mudança que aumenta réplicas/recursos.
---

# Custo (FinOps)

Fonte: OpenCost instalado pelo Terraform da plataforma (`setup-platform`), lendo o mesmo Prometheus. Os pods carregam os labels `app.kubernetes.io/name`, `dev-squad/team` e `dev-squad/cost-center` (campos `team` e `costCenter` no `values.yaml` do chart). Conduza com `sre-platform`.

## 1. Quanto custa (por serviço, por time)
Com acesso ao cluster (o agente pede confirmação antes de qualquer comando no cluster):
```
kubectl -n opencost port-forward svc/opencost 9003:9003
curl -s 'http://localhost:9003/allocation/compute?window=30d&aggregate=label:app.kubernetes.io/name' | jq
curl -s 'http://localhost:9003/allocation/compute?window=30d&aggregate=label:dev-squad/team' | jq
```
Apresente: custo de 30 dias por serviço, parcela ociosa (requests não usados) e tendência.

## 2. Rightsizing (requests seguem o uso, não o chute)
No Prometheus (janela de 14 dias, incluindo um pico de negócio):
- CPU p95 por container: `quantile_over_time(0.95, sum by (namespace, pod, container) (rate(container_cpu_usage_seconds_total{container!=""}[5m]))[14d:5m])`
- Memória máxima: `max_over_time(container_memory_working_set_bytes{container!=""}[14d])`
- Requests atuais: `kube_pod_container_resource_requests{resource=~"cpu|memory"}`
Proposta: request de CPU ≈ p95 × 1,2; request e limit de memória ≈ máximo × 1,3 (memória não se comprime: OOMKill é incidente). Sem limit de CPU. Respeite o HPA: com target de CPU em 70%, request baixo demais faz escalar cedo. Mudança vai por PR no `values-<ambiente>.yaml`, nunca `kubectl edit`.

## 3. Custo nas decisões
- `stack-advisor` e `solutions-architect`: o critério "custo operacional" da matriz usa ordem de grandeza (memória por instância, instâncias para o pico do brief).
- `squad-review`: aumento de `replicaCount`, `maxReplicas`, `resources` ou serviço novo pede a estimativa de custo mensal no PR.
- Orçamento: alerta de custo por time pode ser feito sobre as métricas do OpenCost no Prometheus (ex.: `sum by (label_dev_squad_team) (...)`) com a mesma estrutura de PrometheusRule dos SLOs; combine o limite com o dono do orçamento.

Preços: em nuvem pública o OpenCost usa a tabela do provedor; on-premises, configure o preço customizado do chart (seção `customPricing` dos values do OpenCost).
