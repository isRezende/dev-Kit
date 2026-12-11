---
name: sync-github
description: Publica o roadmap no GitHub — cria milestones, épicos e sub-issues (labels de papel e tamanho, critérios de aceite, dependências) a partir de docs/plan/backlog.json, de forma idempotente. Use após aprovar o roadmap, ao adicionar um novo marco, ou quando pedirem para criar/sincronizar issues do plano.
argument-hint: "[key do milestone]"
---

# Sync com GitHub

Script: `${CLAUDE_PLUGIN_ROOT}/scripts/sync_github.py` (o schema do backlog está no docstring).

1. **Backlog estruturado.** Se `docs/plan/backlog.json` não existir ou estiver defasado em relação a `docs/plan/roadmap.md`, peça ao agente `tech-lead` para gerá-lo/atualizá-lo. Cada tarefa precisa de critérios de aceite testáveis, `role`, `size` (P/M/G) e `depends_on`. Tarefas `G` devem ser quebradas antes.
2. **Pré-requisitos.** `gh auth status` ok e repositório no GitHub (`gh repo view`). As labels vêm de `/dev-squad:setup-github`; se ele ainda não rodou, sugira rodar antes.
3. **Simule e mostre:**
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/sync_github.py" --dir . [--milestone <key>] --dry-run`
   Apresente quantos milestones, épicos e tarefas serão criados e quais já existem.
4. **Com aprovação, aplique** (mesmo comando sem `--dry-run`, com `--json`) e reporte: issues criadas com links, sub-issues vinculadas, fallbacks para task list e avisos.
5. **Próximo passo:** liste as tarefas prontas (sem dependências abertas, tamanho P/M) e explique que aplicar a label `squad:implement` numa delas dispara a implementação pelo agente. Não aplique a label por conta própria: quem aplica atesta o conteúdo da issue.

Itens já sincronizados não são alterados pelo script; mudanças de escopo depois do sync se fazem no próprio GitHub.
