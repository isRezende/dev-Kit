---
name: tech-debt
description: Registra, prioriza e planeja o pagamento de dívida técnica com custo explícito (juros e principal) em docs/evolution/debt.json, liga os TODO/FIXME do código a itens do registro e leva os de maior retorno para o backlog. Use quando falarem em dívida técnica, refatoração, "código legado", TODO/FIXME espalhados, ou ao planejar a próxima iteração.
---

# Dívida técnica

Script: `${CLAUDE_PLUGIN_ROOT}/github/squad/evolution.py` (schema no docstring). Conduza com `tech-lead`; `sre-platform`, `security-engineer` e `qa-engineer` trazem os itens das suas áreas.

## 1. Levantar (evidência, não opinião)
- Marcadores no código: `python3 "${CLAUDE_PLUGIN_ROOT}/github/squad/evolution.py" --dir . --json` mostra os TODO/FIXME/HACK sem ID e os já ligados.
- Sinais que custam caro: postmortems em `docs/ops/postmortems/` (ações não feitas), arquivos com mais mudanças e mais bugs (`git log --format= --name-only --since=6.months | sort | uniq -c | sort -rn | head -20`, cruzado com issues `type:bug`), testes instáveis, dependências com major atrasado, achados `Importante` recorrentes no squad-review, exceções no `.trivyignore`/`.zap/rules.tsv`.

## 2. Registrar com custo
Para cada item: `interest` 1–5 (quanto custa carregar por mês: incidentes, horas perdidas, risco) e `principal` 1–5 (esforço para pagar), com uma frase de evidência em `notes`. Prioridade = juros ÷ principal. Mostre a tabela e espere aprovação antes de gravar `docs/evolution/debt.json`.
No código, troque o marcador solto por `TODO(DEBT-007): ...`. Marcador sem item é dívida invisível; o check `evolution` acusa ID inexistente ou de item pago.

## 3. Planejar o pagamento
- Proponha reservar uma fração fixa de cada iteração (comum: 15–20%) para os itens de maior prioridade, em vez de "sprint de refatoração".
- Itens escolhidos viram tarefas em `docs/plan/backlog.json` (épico "Dívida técnica", label `debt`) e recebem `issue` no registro depois do `sync-github`.
- Ao pagar: status `paid` e remova os marcadores (o check falha se ficarem).

## 4. Fechamento
`--write` atualiza `docs/evolution/README.md`. Commit sugerido: `chore(debt): registra e prioriza dívida técnica`.
