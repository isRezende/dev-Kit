---
name: setup-platform
description: Gera release e infraestrutura como código para Kubernetes — Helm chart por serviço (canary com Argo Rollouts analisado pelos SLOs, migrações como hook antes do rollout, pod endurecido, HPA, PDB, NetworkPolicy), Role mínima do pipeline e Terraform da plataforma do cluster (namespaces com Pod Security, kube-prometheus-stack, Argo Rollouts). Use antes do primeiro deploy, quando pedirem Helm, canary, rollout progressivo, migração de banco no deploy, Terraform/IaC do cluster ou devcontainer.
argument-hint: "[--charts|--terraform]"
---

# Plataforma e release como código

Script: `${CLAUDE_PLUGIN_ROOT}/scripts/platform_iac.py` (o que gera está no docstring). Conduza com `sre-platform`; `data-engineer` revisa migrações; `security-engineer` revisa RBAC e NetworkPolicy.

Pré-requisitos: `.claude/stack.json` com Dockerfile por serviço; `docs/ops/slos.json` (skill `setup-observability`) para a análise automática do canary. Sem SLO, o chart sai com `rollout.analysis.enabled: false` e o canary só avança por tempo.

## 1. Decisões a confirmar com o usuário (uma tabela, uma aprovação)
- **Canary** (padrão) ou rolling simples (`rollout.enabled: false`). Canary exige Argo Rollouts no cluster.
- **Passos do canary**: padrão 20% → 2 min → 50% → 3 min → 100%. Sem service mesh, o peso é a proporção de pods; com 3 réplicas, 20% vira 1 pod.
- **Limite de aborto**: a análise compara a fração de requisições ruins de cada SLO com 10 × o budget (99,9% → aborta acima de 1% de 5xx). Mostre os números do `--json`.
- **Migrações**: existe banco? Qual ferramenta (veja a seção *Migrações* de `.claude/stacks/<id>.md`)? O comando entra em `migrations.command` no `values.yaml`.
- **Porta e health**: `containerPort` e caminhos de probe batem com o código? (contrato na seção *Health* das regras da stack).

## 2. Gere e revise
```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/platform_iac.py" --dir . --json
```
Arquivos gerenciados são regenerados enquanto tiverem a linha `managed-by: dev-squad`; `values*.yaml`, `deploy/rbac/ci-deployer.yaml`, `*.tfvars` e `backend-*.hcl` são criados uma vez e passam a ser do time. Se `helm` estiver instalado: `helm lint --strict deploy/helm/<slug> --set image.repository=x --set image.digest=sha256:<64 hex>`. Com Terraform: `terraform -chdir=infra/terraform/platform init -backend=false && terraform -chdir=infra/terraform/platform validate`.

## 3. Migrações: a regra que evita incidente
Durante o canary e num rollback, **a versão anterior roda contra o schema novo**. Toda migração precisa ser compatível com a versão anterior (expand/contract):
1. **expand**: adicionar coluna/tabela nullable ou com default; nunca renomear nem remover;
2. código novo escreve nos dois formatos e lê do novo;
3. backfill em lotes (job separado, idempotente);
4. **contract** (remover o antigo) só num release posterior, depois que nenhuma versão em produção depende dele.
O hook roda antes do rollout com `backoffLimit: 0`: se falhar, o release falha e nada novo sobe. Migração destrutiva no mesmo release do código = recusar e propor a sequência acima.

## 4. Cluster (informe; o agente não aplica)
- Plataforma via `infra.yml` (manual, por ambiente): `plan` no environment `platform-<amb>-plan`, `apply` do mesmo plano em `platform-<amb>-apply`, com aprovação. Secret `PLATFORM_KUBE_CONFIG` (admin) só nesses environments.
- Pipeline de deploy: aplique `deploy/rbac/ci-deployer.yaml` no namespace e gere o `KUBE_CONFIG` a partir da ServiceAccount `ci-deployer`, nunca de um admin.
- Rode `setup-github` de novo para gerar `infra.yml`, os environments da plataforma e o check `infra / validate`.

## 5. Fechamento
Sugira o commit (`feat(deploy): chart Helm com canary e migrações; Terraform da plataforma`). Lembre: o primeiro deploy com chart, num namespace que já tem o Deployment criado à mão, colide com o Helm; remova o recurso antigo numa janela combinada ou importe-o (anotações `meta.helm.sh/release-*`).
