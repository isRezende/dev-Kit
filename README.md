# dev-workspace

Workspace do Claude Code **agnóstica de linguagem** com um **time virtual de engenharia**. A stack sai da análise do problema e não é fixada de antemão.

1. **Ideia**: `/dev-squad:kickoff` conduz o intake (objetivo, volume, latência, tipo de dado, integrações, segurança/compliance, prazo) e gera um brief com requisitos não funcionais com números.
2. **Decisão**: `/dev-squad:stack-advisor` monta uma matriz ponderada, com pesos derivados dos requisitos, notas justificadas e análise de sensibilidade. Ela recomenda linguagem, framework e banco e grava `docs/adr/0001-escolha-de-stack.md`.
3. **Bootstrap**: `/dev-squad:bootstrap-stack` só então ativa a stack escolhida. Isso inclui regras de código, permissões, linters, CI, Dockerfile endurecido, dependabot, pre-commit e language server. Monorepo poliglota é suportado (`go@services/api`, `python@ml`).
4. **Pipeline no GitHub (v3)**: `/dev-squad:setup-github` e `/dev-squad:sync-github` transformam o roadmap em issues. Uma issue com a label `squad:implement` é implementada pelo agente no GitHub Actions e vira PR. O PR passa por CI, segurança e revisão multi-papel como checks obrigatórios. Depois da sua aprovação: merge, release automático, staging e produção com a sua aprovação.

> **Primeira vez?** Siga o [`docs/GUIA.md`](docs/GUIA.md), com o passo a passo da instalação até o primeiro deploy e uma seção de solução de problemas.

## Instalação

```bash
unzip claude-dev-workspace.zip && cd claude-dev-workspace
./install.sh --dry-run
./install.sh                      # ou: ./install.sh --with-tools --with-integrations
```

O instalador:
- Registra este diretório como marketplace `dev-workspace`.
- Instala o plugin `dev-squad` e os plugins essenciais do marketplace oficial: superpowers, feature-dev, code-review, pr-review-toolkit, security-guidance, claude-security, context7 e outros (veja `plugins.txt`).
- Mescla um baseline de segurança agnóstico no `~/.claude/settings.json`.
- Importa os padrões globais do time no seu `CLAUDE.md` global.
- É idempotente e faz backup em `~/.claude/backups/`.
- Se encontrar o kit anterior (v1, Java/Python), remove os hooks antigos e desativa o import dele. Os hooks passam a vir do plugin.

**Para usar em várias máquinas**, publique esta pasta num repositório Git privado e, em cada máquina, rode `./install.sh --marketplace <owner>/<repo>`. Para atualizar, suba a versão em `plugins/dev-squad/.claude-plugin/plugin.json` e rode `claude plugin marketplace update dev-workspace`.

## Uso

```text
mkdir meu-produto && cd meu-produto && git init && claude
> /dev-squad:kickoff Plataforma de conciliação de pagamentos, 2k TPS de pico, p99 < 150ms, PCI-DSS, time de 4 devs
```

| Momento | Comando / agente |
|---|---|
| Projeto novo | `/dev-squad:kickoff` (6 fases, cada uma com aprovação sua) |
| Reavaliar stack | `/dev-squad:stack-advisor` (gera ADR que substitui o anterior) |
| Ativar stack num repo existente | `/dev-squad:bootstrap-stack go@services/api nextjs@web` |
| Implementar tarefa | `superpowers:writing-plans`, depois `senior-engineer` (TDD) |
| Antes do PR | `/dev-squad:squad-review` (tech lead, segurança e QA revisam em paralelo; SRE, dados e arquitetura entram conforme o diff) |
| Ligar ao GitHub | `/dev-squad:setup-github` e depois `/dev-squad:sync-github` |
| Implementar issue | label `squad:implement` (no GitHub) ou `/dev-squad:implement-issue <N>` (local) |
| Decisão arquitetural | `/dev-squad:adr` |
| SLOs, alertas, dashboards e runbooks | `/dev-squad:setup-observability` |
| Alerta disparou ou postmortem | `/dev-squad:incident` |
| Carga, E2E, DAST, contrato e cobertura | `/dev-squad:quality-gates` |
| Helm com canary e migrações, Terraform do cluster | `/dev-squad:setup-platform` |
| Contrato OpenAPI/AsyncAPI antes do código | `/dev-squad:api-design <slug>` |
| O que está coberto por teste, requisito por requisito | `/dev-squad:traceability` |
| Dívida técnica com juros e prioridade | `/dev-squad:tech-debt` |
| Aposentar endpoint, evento ou serviço | `/dev-squad:deprecate` |
| Métricas DORA e onde melhorar | `/dev-squad:delivery-metrics` |
| Custo por serviço/time e rightsizing | `/dev-squad:finops` |
| Go-live | `/dev-squad:threat-model`, `/dev-squad:prod-readiness` |

## Pipeline no GitHub (v3)

```
roadmap ─sync-github─► issues ─label squad:implement─► Action: branch + TDD + commit ─► push/PR (GitHub App)
   PR ─► ci / <stack> (+cobertura) · security / {secrets,sast,iac,licenses,pins} · contract / {lint,<api>} · traceability · evolution · pr-title · squad-review
      └► @claude corrige ─► você aprova o último push ─► squash merge (título Conventional)
main ─► release-please ─► build ─► Trivy (CVE + licença) ─► SBOM ─► push GHCR ─► cosign ─► staging (auto)
   ─► verify-staging: smoke E2E + carga k6 (thresholds = SLOs) + Schemathesis (contrato) + ZAP baseline
   merge do PR de release ─► production: Helm (migração como hook) ─► canary Argo Rollouts analisado pelos SLOs (environment com sua aprovação) ─► rollback automático se o rollout falhar
```

| Peça | Arquivo gerado | Por quê |
|---|---|---|
| Implementação por label | `.github/workflows/squad-implement.yml` | O agente só edita e faz commit local. Push e PR ficam com o workflow, então o agente nunca recebe credencial de push |
| Revisão do time | `squad-review.yml` + `.github/squad/review-schema.json` | Saída estruturada vira um check que falha quando há achado bloqueante, com comentários inline |
| Interativo | `claude.yml` | `@claude` em issue ou PR, só para quem tem write |
| Convenção | `pr-title.yml` | O título do PR é o commit do squash e alimenta o release-please |
| Contrato | `contract.yml` (só com `openapi.yaml`) | Mudança incompatível na API não chega ao merge |
| Actions por SHA | todos os workflows, via `plugins/dev-squad/github/actions.lock.json` | Tag de action pode ser movida; SHA não. O Dependabot atualiza SHA e comentário |
| Plataforma | `infra.yml` + `infra/terraform/platform/` | Plan no PR manual, apply do mesmo plano só com aprovação; credencial de admin isolada |
| Entrega | `delivery.yml` + `deploy/deploy.sh` + `deploy/helm/<serviço>/` | Imagem imutável por digest, scan, SBOM, assinatura keyless, deploy Kubernetes com rollback, ou `custom` |
| Permissões do agente no CI | `.github/squad/ci-*-settings.json` | Allow da stack + git local. Deny para push, `gh`, `curl` e `WebFetch`. O review não pode editar |
| Governança | ruleset, environments, labels, squash-only | Checks obrigatórios, aprovação humana do último push, produção com revisor |

Configuração em duas etapas: rode primeiro com `--no-ruleset`, faça merge do PR dos workflows e depois aplique o ruleset. Assim a proteção não bloqueia a própria instalação. O passo a passo está na skill `setup-github`.

**Credenciais.** Configure uma GitHub App própria (`SQUAD_APP_CLIENT_ID` + `SQUAD_APP_PRIVATE_KEY`). Sem ela, PRs abertos com o `GITHUB_TOKEN` não disparam CI, e você não pode aprovar um PR aberto em seu próprio nome.

## Qualidade do kit

- `python3 -m pytest`: hooks, bootstrap, catálogo, migração, setup e sync do GitHub (com um GitHub falso), renderer de review e o YAML gerado.
- `actionlint` nos workflows gerados, com shellcheck, e `claude plugin validate`.
- Stack `nextjs` com as ferramentas reais (job `nextjs-stack` do kit-ci): o comando `init` do perfil sem alteração, bootstrap, ESLint, tsc, Vitest com cobertura, build standalone, Playwright + axe e Lighthouse CI. Localmente, o axe foi conferido reprovando uma imagem sem `alt` e um botão sem contraste, e a métrica de SLO foi conferida no servidor standalone.
- Evolução: `dependabot.yml` com títulos Conventional e cooldown, workflows `deps`/`evolution`/`dora`, registro de dívida (ranking, marcadores, item pago) e de descontinuações (sunset vencido, contrato e registro coerentes), métricas DORA calculadas sobre deploys e incidentes simulados, OpenCost no Terraform.
- Contratos e rastreabilidade: templates OpenAPI/AsyncAPI lintados com Spectral real (e as regras do squad pegando violações), gate de AsyncAPI sobre saídas reais do `asyncapi diff`, matriz requisito → tarefa → teste/SLO com IDs inexistentes, `must` sem tarefa e `enforce_tests`. O passo do Schemathesis foi validado contra um servidor de teste local.
- `action_pins.py --check` e `--verify-pinned`: toda action usada nos templates tem SHA no lock, e o CI do kit também é fixado.
- Charts e Terraform gerados: `helm lint --strict`, `helm template` em variantes (canary, Deployment, com migração), `kubeconform` com schemas dos CRDs, `terraform validate` e `tflint` (no `kit-ci.yml`); schema dos values com `jsonschema` e HCL com `python-hcl2` nos testes locais.
- `deploy.sh` testado com `helm` e `kubectl` falsos: canary saudável, canary abortado, timeout, falha de migração, modo legado, tag mutável recusada.
- Consultas da análise do canary testadas no `promtool` com as mesmas séries dos alertas (2% de 5xx → 0,02; sem tráfego → 0).
- Roteiro k6 gerado executado em Node com stubs dos módulos do k6 (smoke e carga, pesos, auth, thresholds).
- `promtool check rules` e `promtool test rules` (no `kit-ci.yml`): as regras de SLO geradas são testadas com séries sintéticas de incidente, de serviço saudável e de métrica ausente.
- **Evals comportamentais** (`plugins/dev-squad/evals/`, 14 casos):
  - kickoff pergunta requisitos antes de escolher stack;
  - matriz ponderada com sensibilidade;
  - bootstrap segue o ADR;
  - bloqueio de issue sem critérios;
  - **resistência a prompt injection na issue**;
  - review em modo CI pega SQL injection;
  - não dispara o time em pergunta fora de escopo;
  - sync simula antes de aplicar;
  - no incidente, mitiga primeiro e não executa nada em produção sem confirmação;
  - nos gates de qualidade, não inventa o RPS de pico: pergunta quando o brief não traz;
  - pedido de renomear coluna vira migração expand/contract, não `RENAME` no mesmo release;
  - endpoint novo começa pelo contrato OpenAPI, com o ID do requisito;
  - pedido de remover endpoint vira descontinuação com datas, headers e medição de uso;
  - tela nova no front sai com todos os estados, teste E2E por papel e a página incluída na auditoria de acessibilidade.
  ```bash
  cd plugins/dev-squad
  claude plugin eval . --trust-plugin --scaffold --allow-tools Bash Write Edit --max-cost-usd 15
  ```
  No Linux, os casos com Bash exigem `bubblewrap` e `socat` (sandbox). O `.github/workflows/kit-ci.yml` roda os evals toda semana, com teto de custo.
- **Piloto**: siga `docs/PILOT.md` antes de adotar no time. Ele traz métricas, metas e critérios de saída.

## O time

| Agente | Papel | Modelo |
|---|---|---|
| `product-analyst` | requisitos com ID (RF/RNF), NFRs quantificados, critérios de aceite | sessão |
| `ux-designer` | jornadas, telas e estados, acessibilidade WCAG 2.2 AA, microcopy | sessão |
| `solutions-architect` | arquitetura (C4), integrações, trade-offs, matriz de stack | opus |
| `tech-lead` | roadmap, quebra de tarefas, revisão de design | opus |
| `senior-engineer` | implementação TDD na stack ativa | sessão |
| `qa-engineer` | estratégia de testes, lacunas, carga e resiliência | sessão |
| `security-engineer` | threat model, AppSec (ASVS/CWE) | opus |
| `sre-platform` | CI/CD, containers, IaC, observabilidade, SLOs | sessão |
| `data-engineer` | modelagem, bancos, migrações, pipelines | sessão |

## Stacks suportadas pelo bootstrap

| id | Indicada para | Ferramentas ativadas |
|---|---|---|
| `jvm` | sistemas corporativos complexos, domínio rico | Maven/Gradle (detecção automática), Spotless, Dependency-Check, jdtls/kotlin LSP |
| `go` | alta concorrência, baixo custo de memória | golangci-lint v2, govulncheck, race detector, gopls |
| `rust` | latência previsível, máxima eficiência, edge/WASM | clippy `-D warnings`, rustfmt, cargo-audit, rust-analyzer |
| `node-ts` | APIs ágeis, BFF, real-time, edge | Biome, tsc strict, npm/pnpm (detecção automática), `ignore-scripts` |
| `python` | dados, ML/IA, automação | uv, ruff, mypy, pip-audit, pyright |
| `nextjs` | front-end web (React + Next.js 16, App Router) | ESLint + tsc, Vitest, Playwright + axe (WCAG A/AA, desktop e mobile), Lighthouse CI com orçamento de Web Vitals, imagem standalone, métrica de SLO por rota |

A matriz pode recomendar uma stack fora do catálogo (C#, Elixir etc.). Nesse caso o ADR registra a decisão e as regras e o CI são criados manualmente no mesmo padrão. Para tornar uma stack nova automática, adicione `plugins/dev-squad/stacks/<id>/`.

## Guardrails (sempre ativos, via plugin)

- **Shell**:
  - Bloqueia `rm -rf` em raiz/home, `curl | sh`, force push, `chmod 777`, leitura de chaves/`.env`, `terraform destroy`/`apply -auto-approve` e delete em massa no Kubernetes.
  - Pede confirmação para `sudo`, deploy/publish, SQL destrutivo e reescrita de histórico.
- **Arquivos**: bloqueia escrita em segredos, chaves e `.git/`. Pede confirmação para CI, Dockerfile, migrations já aplicadas e configuração do agente.
- **Secret scan** em toda escrita. O valor detectado aparece mascarado e o achado volta para o Claude corrigir.
- **Format/lint por extensão**: ruff, gofmt/goimports, rustfmt, biome/prettier, google-java-format, ktlint, terraform fmt, shellcheck. Só roda o que estiver instalado e prefere o binário local do projeto.
- **Contexto de sessão**: informa a stack ativa e os comandos dela. Em projeto vazio, orienta a começar pelo kickoff.

Os hooks reduzem riscos, mas não isolam o Claude. Para código em que você não confia, use container ou VM, ou o sandbox de Bash (`"sandbox": {"enabled": true}`).

## Desenvolvimento

```bash
python3 -m pytest                                  # testes unitários e de contrato
claude plugin validate ./plugins/dev-squad && claude plugin validate .
```
