---
name: kickoff
description: Conduz um projeto novo do zero com o time virtual, em fases com aprovação humana — intake de requisitos, decisão de stack com ADR, arquitetura, threat model, bootstrap da stack e roadmap. Use quando o usuário quiser começar um software/serviço/produto novo, descrever uma ideia a construir, ou disser "kickoff", "novo projeto", "começar do zero". Retoma de onde parou se as fases anteriores já existirem.
argument-hint: "[descrição da ideia]"
---

# Kickoff do projeto

Você é o **facilitador** do time virtual. Cada fase é executada pelo agente do papel indicado e termina num **portão**: mostre o resumo do artefato e peça aprovação explícita antes de seguir. Nunca escreva código de produto antes da Fase 4.

## Retomada
Antes de começar, verifique quais artefatos já existem e comece pela primeira fase incompleta, dizendo ao usuário onde está:

| Fase | Artefato que marca como concluída |
|---|---|
| 0 Intake | `docs/product/brief.md` + `docs/product/requirements.json` |
| 0b UX (se houver interface) | `docs/ux/flows.md` |
| 1 Stack | `docs/adr/0001-*.md` com status `aceito` |
| 2 Arquitetura | `docs/architecture/overview.md` |
| 3 Ameaças | `docs/security/threat-model.md` |
| 4 Bootstrap | `.claude/stack.json` |
| 4b Contratos (se houver API/eventos) | `<path>/api/openapi.yaml` ou `asyncapi.yaml` |
| 5 Roadmap | `docs/plan/roadmap.md` + `docs/plan/backlog.json` |
| 5b Operação | `docs/ops/slos.json` + `deploy/observability/` |
| 5c Qualidade | `docs/quality/load.json` + `tests/load/` |
| 5d Plataforma | `deploy/helm/` + `infra/terraform/platform/` |
| 6 GitHub (opcional) | `.github/workflows/squad-implement.yml` + `docs/plan/github-map.json` |

Crie uma tarefa por fase na lista de tarefas e atualize conforme avança.

## Fase 0 — Intake (`product-analyst`)
Use a ideia em `$ARGUMENTS` (se houver) e a conversa. Colete, em no máximo 2 rodadas de perguntas agrupadas: objetivo e métrica de sucesso; usuários e jornadas; volume (RPS pico, dados/dia, crescimento); latência alvo (p99) das operações críticas; tipo de dado; integrações; segurança e compliance; prazo, tamanho e skills do time; orçamento e restrições de cloud/tecnologia. O que o usuário não souber vira **premissa** explícita. Delegue ao agente `product-analyst` a escrita de `docs/product/brief.md` e de `docs/product/requirements.json` (IDs RF/RNF).
**Portão:** mostre NFRs quantificados, premissas e perguntas abertas. Aprovação para seguir.

## Fase 0b — UX (`ux-designer`, só se o produto tem interface)
Jornadas, telas com estados e critérios de acessibilidade em `docs/ux/`; os critérios de a11y viram RNF em `requirements.json`.
**Portão:** jornadas e telas principais.

## Fase 1 — Decisão de stack
Execute a skill `stack-advisor` (matriz de decisão → ADR 0001).
**Portão:** recomendação + sensibilidade + ADR. Com aprovação, marque o ADR como `aceito`.

## Fase 2 — Arquitetura (`solutions-architect` + `data-engineer`)
Em paralelo: `solutions-architect` escreve `docs/architecture/overview.md` (C4 em Mermaid, integrações, qualidades, implantação); `data-engineer` contribui com a seção de dados (modelo inicial, armazenamento por tipo, migrações). Decisões estruturais adicionais viram ADRs (skill `adr`).
**Portão:** diagrama de containers + 3 principais trade-offs.

## Fase 3 — Ameaças (`security-engineer`)
Execute a skill `threat-model` sobre a arquitetura e grave em `docs/security/threat-model.md`. Os controles obrigatórios viram requisitos no roadmap.
**Portão:** ameaças Altas/Críticas e suas mitigações.

## Fase 4 — Bootstrap da stack
Execute a skill `bootstrap-stack` com a(s) stack(s) do ADR 0001. Ela gera o esqueleto com o gerador oficial (com aprovação), ativa regras, permissões, linters, CI e LSP, e valida build/test.
**Portão:** build e testes verdes no esqueleto; ferramentas faltantes listadas.

## Fase 4b — Contratos (se houver API ou eventos)
Execute a skill `api-design` para cada serviço que expõe API/eventos: contrato antes do código, validado pelo Spectral.
**Portão:** tabela operação/evento → requisito.

## Fase 5 — Roadmap (`tech-lead` + `qa-engineer` + `sre-platform`)
`tech-lead` escreve `docs/plan/roadmap.md` e o backlog estruturado `docs/plan/backlog.json` (schema em `${CLAUDE_PLUGIN_ROOT}/scripts/sync_github.py`): marco 1 = walking skeleton (endpoint/job mínimo, CI verde, deploy em ambiente de dev, logs/métricas/traces, health checks). `qa-engineer` anexa a estratégia de testes (`docs/quality/test-strategy.md`); `sre-platform` anexa o plano de entrega e observabilidade.
**Portão:** apresente o roadmap e o backlog.

## Fase 5b — Operação (antes do primeiro deploy em produção)
Execute a skill `setup-observability` (SLOs a partir do brief, alertas, dashboard e runbooks). Sem ela, o `prod-readiness` reprova o item de observabilidade.

## Fase 5c — Gates de qualidade (depois da 5b)
Execute a skill `quality-gates` (roteiro k6 com thresholds dos SLOs, DAST, contrato, cobertura). Sem ela, `delivery / verify-staging` bloqueia a promoção para produção.

## Fase 5d — Plataforma e release (depois da 5c)
Execute a skill `setup-platform` (chart Helm por serviço com canary e migrações, RBAC do pipeline, Terraform da plataforma). O devcontainer já veio do bootstrap (`.devcontainer/devcontainer.json`).

## Fase 6 — Pipeline no GitHub (opcional, recomendado)
Se o repositório estiver no GitHub: execute a skill `setup-github` (workflows, release, deploy, proteção) e depois `sync-github` (milestones, épicos e sub-issues).
**Portão final:** mostre as tarefas prontas e explique os dois caminhos de execução: aplicar `squad:implement` numa issue (o agente implementa no GitHub Actions e abre PR) ou trabalhar localmente com `/dev-squad:implement-issue <N>`. Sem GitHub, siga com `superpowers:writing-plans` → `senior-engineer` (TDD) → `/dev-squad:squad-review`.

## Regras
- Fases 2, 3 e partes da 5 podem rodar agentes em paralelo (várias chamadas de agente na mesma mensagem) quando não dependem entre si.
- Mantenha cada resumo de portão curto: decisão, por quê, o que muda se o usuário discordar.
- Se o usuário mudar um requisito depois da Fase 1, reavalie a matriz e, se o vencedor mudar, crie um ADR que substitui o 0001.
