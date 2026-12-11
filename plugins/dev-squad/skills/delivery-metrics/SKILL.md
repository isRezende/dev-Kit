---
name: delivery-metrics
description: Métricas DORA de entrega (frequência de deploy, lead time da mudança, tempo de recuperação, taxa de falha de mudança, taxa de retrabalho) a partir dos deploys de produção e incidentes no GitHub, com leitura do que fazer a seguir. Use quando perguntarem como está a entrega do time, DORA, lead time, frequência de deploy, MTTR ou change failure rate.
---

# Métricas de entrega (DORA)

Script: `${CLAUDE_PLUGIN_ROOT}/github/squad/dora.py` (definições no docstring); no GitHub, o workflow `dora` publica toda segunda-feira na issue "Métricas DORA".

## Passos
1. `python3 "${CLAUDE_PLUGIN_ROOT}/github/squad/dora.py" --repo <dono/repo> --days 28 --json` (usa o `gh` autenticado; só leitura).
2. Leia as cinco métricas juntas, comparando com o período anterior. Velocidade sem estabilidade (deploy frequente com falha de mudança subindo) não é melhora.
3. Diagnóstico pelo gargalo, com evidência:
   - lead time alto → onde o tempo para: PR esperando revisão, CI lento, release acumulando (veja os tempos dos workflows e dos PRs);
   - falha de mudança alta → o que os gates deixaram passar (postmortems com `causa:deploy`, verify-staging, cobertura do canary);
   - recuperação lenta → rollback manual, alerta tardio, runbook incompleto;
   - retrabalho alto → hotfixes: qualidade do que chega a produção.
4. Proponha no máximo três ações, cada uma com a métrica que deve mover.

## Para os números serem verdadeiros
- Deploy em produção só pelo `delivery.yml` (environment `production`): deploy manual não entra na conta.
- Incidente causado por deploy: issue com `incident` + `causa:deploy` (a skill `incident` aplica); o hotfix cita a issue (`#N`) no commit ou no título do PR.
- Não compare times por essas métricas nem as transforme em meta individual: elas orientam melhoria do sistema de entrega.
