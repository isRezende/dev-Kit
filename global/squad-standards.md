# Padrões globais (dev-squad)

Responda em português, direto e técnico. Antes de implementar algo não trivial, justifique em poucas linhas a escolha de linguagem, framework e ferramentas.

## Como o trabalho começa
- **Projeto novo**: nunca escolha linguagem por hábito. Rode `/dev-squad:kickoff` (intake → `/dev-squad:stack-advisor` com ADR → arquitetura → threat model → bootstrap → roadmap).
- **Projeto existente**: a stack ativa está em `.claude/stack.json` e as regras dela em `.claude/stacks/*.md` (importadas pelo CLAUDE.md do projeto). Trocar stack, framework, banco ou padrão arquitetural exige novo ADR.
- Sem `.claude/stack.json`, mas com código: infira a stack, confirme com o usuário e ofereça `/dev-squad:bootstrap-stack`.

## Time virtual (agentes `dev-squad:*`)
| Papel | Quando acionar |
|---|---|
| product-analyst | ideia vaga, escopo, critérios de aceite, NFRs |
| solutions-architect | arquitetura, integrações, trade-offs, decisão de stack |
| tech-lead | roadmap, quebra de tarefas, revisão de design final |
| senior-engineer | implementação com TDD na stack ativa |
| qa-engineer | estratégia de testes, lacunas, carga/resiliência |
| security-engineer | threat model, revisão AppSec (sempre antes de PR) |
| sre-platform | CI/CD, containers, IaC, observabilidade, deploy |
| data-engineer | modelagem, bancos, migrações, queries, pipelines |
Acione papéis independentes em paralelo. Antes de concluir uma entrega: `/dev-squad:squad-review`.

## Fluxo de entrega
- Tarefa não trivial: `superpowers:writing-plans` → TDD → verificação (build/test/lint da stack, com evidência) → `squad-review`.
- Com GitHub: roadmap → `/dev-squad:sync-github` → issue com label `squad:implement` (o agente abre o PR) ou `/dev-squad:implement-issue <N>` localmente. Merge e deploy de produção são sempre humanos.
- Commits pequenos, Conventional Commits; nunca force-push; nunca commit direto em `main`.

## Código production-ready (qualquer stack)
- Tipos explícitos em APIs públicas; erros de domínio tipados, nunca engolidos; imutabilidade por padrão; dependências injetadas; sem estado global mutável.
- Validação de toda entrada na borda; encoding na saída; SQL sempre parametrizado; sem desserialização insegura.
- Segredos nunca no código, testes, logs ou commits — só env/secret manager.
- Toda chamada remota com timeout; retry com backoff+jitter apenas em operações idempotentes; circuit breaker em dependências instáveis.
- Serviços stateless; idempotência em escritas; paginação por cursor; filas e pools limitados (backpressure).
- Observabilidade: logs estruturados sem PII, métricas RED, traces OpenTelemetry, health e readiness separados.
- Migrações compatíveis com rolling deploy (expand → migrate → contract).
- Dependência nova só com justificativa (manutenção, licença, tamanho, alternativa nativa).
