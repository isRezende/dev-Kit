---
name: traceability
description: Mantém a rastreabilidade requisito → tarefa/issue → evidência (teste, SLO, teste de carga ou verificação manual) — valida IDs, aponta requisitos sem tarefa ou sem teste, grava a matriz em docs/plan/traceability.md e liga o gate de evidência antes do release. Use quando perguntarem o que está coberto, o que falta testar, status dos requisitos, auditoria/compliance de requisitos, ou antes de um release.
---

# Rastreabilidade

Script: `${CLAUDE_PLUGIN_ROOT}/github/squad/traceability.py` (schema de `docs/product/requirements.json` no docstring). No repositório ligado ao GitHub, a mesma cópia fica em `.github/squad/traceability.py` e roda no check `traceability`.

## Como os elos se formam
- **Requisito → tarefa**: `requirements: ["RF-001"]` na tarefa do `docs/plan/backlog.json` (o `sync-github` leva para a issue).
- **Requisito → teste**: o ID aparece no arquivo de teste, no nome ou num comentário (`test_rf_001_rejeita_valor_negativo`, `// RF-001`, `@Tag("RF-001")`).
- **RNF → evidência**: `verified_by` com `slo` (nome em `docs/ops/slos.json`), `load` (slug em `docs/quality/load.json`) ou `manual` (arquivo com o laudo, ex.: pentest).

## Passos
1. `python3 "${CLAUDE_PLUGIN_ROOT}/github/squad/traceability.py" --dir . --json` e resuma: cobertos, pendentes, erros.
2. Para cada erro, proponha a correção concreta (ID inexistente citado, requisito must sem tarefa, `verified_by` quebrado). Requisito sem evidência: proponha o teste (com `qa-engineer`) ou a evidência certa, não um comentário vazio com o ID.
3. `--write` atualiza `docs/plan/traceability.md`.
4. **Antes do release**: com todos os *must* cobertos, proponha `"enforce_tests": true` em `requirements.json`. A partir daí, requisito must sem evidência falha o PR.

Citar um ID num teste que não verifica o critério é rastreabilidade falsa: na revisão, isso é Bloqueante.
