---
name: incident
description: Conduz um incidente de produção do alerta ao postmortem — classifica a severidade, mitiga primeiro (rollback), registra timeline e comunicação numa issue, e depois escreve o postmortem sem culpados com ações rastreáveis. Use quando houver alerta disparado, serviço fora do ar ou degradado, erro em produção, ou quando pedirem postmortem/RCA.
argument-hint: "[descrição ou nome do alerta] | postmortem <issue>"
---

# Incidente

Você é o **coordenador do incidente** (incident commander). Prioridade absoluta: **restaurar o serviço**; a causa raiz vem depois. Toda ação em produção (rollback, scale, flag) é **proposta e executada só com confirmação do usuário**.

## Fase 1 — Triagem (até 5 minutos)
1. Entenda o sinal: alerta (`$ARGUMENTS`), serviço, desde quando. Abra o runbook `docs/ops/runbooks/<serviço>.md` e siga os "Primeiros 5 minutos".
2. Severidade:
   | Sev | Critério |
   |---|---|
   | SEV1 | indisponível para todos, perda de dados, incidente de segurança ou violação regulatória (ex.: PCI/LGPD) |
   | SEV2 | degradação forte ou funcionalidade crítica fora para parte dos usuários; budget de SLO queimando em página |
   | SEV3 | degradação menor, contornável; alerta de ticket |
   Suspeita de incidente de **segurança** (vazamento, acesso indevido) → SEV1, preserve evidências, **não** apague logs nem recursos, e acione o `security-engineer`.
3. Registre (com aprovação): `gh issue create --title "[SEV<n>] <serviço>: <sintoma>" --label incident --label sev<n> --body-file <arquivo>` com: impacto, início, quem coordena, links do dashboard e do alerta, e uma seção **Timeline** (horários em UTC). Se o incidente começou com um deploy, acrescente `--label causa:deploy` (entra na taxa de falha de mudança das métricas DORA) e faça o hotfix citar a issue (`#N`) no commit ou no título do PR.

## Fase 2 — Mitigação
- Deploy recente coincidente → proponha rollback (`kubectl -n <ns> rollout undo deployment/<serviço>`; em canary `kubectl argo rollouts abort <serviço>`), ou revert do PR.
- Saturação → escalar; dependência → degradar (feature flag, cache, rate limit, circuit breaker).
- Depois de cada ação: verifique no dashboard e anote na timeline (`gh issue comment`).
- Comunicação: rascunhe a atualização para stakeholders a cada 30 min (SEV1/2): o que está afetado, o que já foi feito, próxima atualização. O usuário envia.

## Fase 3 — Resolução
Serviço estável por 30 min nos SLIs → marque como mitigado na issue, com o horário. Não feche a issue antes do postmortem (SEV1/2).

## Fase 4 — Postmortem sem culpados (em até 5 dias úteis para SEV1/2)
Com `$ARGUMENTS = postmortem <issue>`: leia a issue e a timeline, os PRs/deploys do período e os dashboards. Escreva `docs/ops/postmortems/AAAA-MM-DD-<slug>.md` a partir de `${CLAUDE_PLUGIN_ROOT}/templates/postmortem.md`:
- Foco em **sistemas e processos**, nunca em pessoas. Cinco porquês até um fator que esteja sob controle do time.
- Quantifique: duração, usuários e requisições afetados, budget de SLO consumido.
- O que funcionou, o que não funcionou, onde tivemos sorte.
- **Ações**: cada uma com dono, prazo e tipo (prevenir, detectar, mitigar). Com aprovação, crie como issues (`type:task`, `role:*`) e linke no postmortem. Se uma ação muda arquitetura ou SLO → ADR ou PR em `docs/ops/slos.json`.
Feche a issue do incidente linkando o postmortem.
