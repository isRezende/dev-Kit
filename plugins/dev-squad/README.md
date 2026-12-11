# dev-squad

Time virtual de engenharia para o Claude Code, agnóstico de linguagem. O trabalho começa pelo problema, não pela linguagem. Você descreve a ideia, o time levanta requisitos não funcionais com números, uma matriz de decisão recomenda linguagem, framework e banco, e a escolha fica registrada em ADR. Só depois a workspace ativa as regras, linters, testes, CI e language server da stack escolhida.

## Fluxo

```
/dev-squad:kickoff  ─►  0 intake (product-analyst)          docs/product/brief.md
                        1 /dev-squad:stack-advisor           docs/adr/0001-escolha-de-stack.md
                        2 arquitetura (solutions-architect, data-engineer)   docs/architecture/overview.md
                        3 /dev-squad:threat-model            docs/security/threat-model.md
                        4 /dev-squad:bootstrap-stack         .claude/stack.json + regras, CI, lint, LSP
                        5 roadmap (tech-lead, qa, sre)       docs/plan/roadmap.md
                        cada fase termina num portão de aprovação humana
                        6 /dev-squad:setup-github + /dev-squad:sync-github   workflows, proteção, issues
dia a dia: issue + label squad:implement ─► PR do agente ─► CI + squad-review ─► você aprova ─► release ─► staging ─► produção
```

## Componentes

| Tipo | Itens |
|---|---|
| Agentes | `product-analyst`, `ux-designer`, `solutions-architect`, `tech-lead`, `senior-engineer`, `qa-engineer`, `security-engineer`, `sre-platform`, `data-engineer` |
| Skills | `kickoff`, `stack-advisor`, `bootstrap-stack`, `setup-github`, `sync-github`, `implement-issue`, `squad-review`, `setup-observability`, `quality-gates`, `setup-platform`, `api-design`, `traceability`, `tech-debt`, `deprecate`, `delivery-metrics`, `finops`, `incident`, `adr`, `threat-model`, `prod-readiness` |
| Scripts | `bootstrap_stack.py`, `setup_github.py`, `sync_github.py`, `observability.py`, `quality_gates.py`, `platform_iac.py`, `api_contracts.py`, `action_pins.py` (stdlib; `gh` para o GitHub, `git ls-remote` para atualizar pins) |
| Templates GitHub | `github/`: workflows (implement, review, claude, pr-title, delivery, contract, traceability, infra, deps, evolution, dora), scripts de CI em `github/squad/` (review, rastreabilidade, gate de AsyncAPI, evolução, DORA), issue/PR templates, `deploy.sh` |
| Evals | `evals/`: 14 casos para `claude plugin eval` |
| Templates | `templates/postmortem.md`, `api-templates/` (OpenAPI, AsyncAPI, Spectral), `deploy-templates/` (Helm, Terraform) |
| Stacks | `jvm` (Java/Kotlin), `go`, `rust`, `node-ts`, `python`, `nextjs` (React + Next.js). Monorepo poliglota com `id@subdir` |
| Hooks | `guard_bash` (comandos destrutivos e supply chain), `protect_files` (segredos, CI, migrations), `secret_scan`, `format_lint` (por extensão, usa só as ferramentas instaladas), `session_context` (injeta a stack ativa) |

## Adicionar uma stack

Crie `stacks/<id>/` com `profile.json` (mesmo schema dos existentes), `rules.md` e `files/`. O teste `test_catalog_profiles_are_valid` e o comando `bootstrap_stack.py --list` validam o perfil.

Requer: Claude Code, Python 3.10+. Dependências: `superpowers` e `security-guidance` do marketplace oficial.
