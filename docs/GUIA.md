# Guia do dev-squad: da instalação ao primeiro deploy

Este guia leva você do zero até uma issue implementada pelo agente e publicada em produção. Siga na ordem: cada passo termina com o que você deve ver. Para a referência completa, consulte o `README.md`; para validar o kit com o time, o `docs/PILOT.md`.

**Prefere ver antes de ler?** O vídeo de cerca de 2 minutos (`docs/video/`, gerado com `./render.sh`) mostra o fluxo inteiro com o mesmo caso de uso deste guia.

**Tempo estimado:** 30 minutos até o primeiro projeto local (partes 1 e 2) e mais cerca de 1 hora para ligar ao GitHub e fazer o primeiro deploy (partes 3 a 5).

---

## Parte 1: instalação

### 1.1 Pré-requisitos

| Item | Como verificar | Observação |
|---|---|---|
| Claude Code | `claude --version` | Instalação: https://code.claude.com/docs/en/setup |
| git | `git --version` | |
| Python 3.10+ | `python3 --version` | Os hooks e scripts usam só a biblioteca padrão |
| GitHub CLI autenticado | `gh auth status` | Necessário a partir da parte 3 |
| Homebrew **ou** uv | `brew --version` / `uv --version` | Só para `--with-tools` |

Por sistema:
- **macOS:** tudo funciona nativamente.
- **Linux:** para rodar os evals (parte 7), instale também `bubblewrap` e `socat`, por exemplo com `sudo apt install bubblewrap socat`.
- **Windows:** use o **WSL2** e faça tudo dentro dele. Não rode o kit no PowerShell.

As ferramentas de cada linguagem (Go, JDK, Node, uv, cargo) não precisam estar instaladas agora: o bootstrap da stack lista o que faltar e instala com a sua permissão.

### 1.2 Instalar

```bash
unzip claude-dev-workspace.zip
cd claude-dev-workspace
./install.sh --dry-run        # mostra tudo o que vai mudar, sem mudar nada
./install.sh                  # instala
```

Flags úteis:
- `--with-tools`: instala gitleaks, semgrep, trivy e pre-commit.
- `--with-integrations`: adiciona os plugins semgrep, sonatype-guide, github, playwright, terraform e sentry. Eles exigem conta ou token.
- `--marketplace <owner>/<repo>`: usa o kit publicado no GitHub. Veja o passo 3.1.

**O que você deve ver:** linhas `✓` para cada plugin e, no final, `✓ dev-squad habilitado`. O backup do que existia fica em `~/.claude/backups/dev-workspace-<data>/`.

### 1.3 Conferir

```bash
claude plugin details dev-squad@dev-workspace
```
Devem aparecer **10 skills**, **8 agentes** e **3 hooks**. Se o Claude Code já estava aberto, rode `/reload-plugins` dentro dele.

---

## Parte 2: primeiro projeto (local)

### 2.1 Começar pelo problema

```bash
mkdir meu-servico && cd meu-servico && git init
claude
```
Ao abrir, o hook de sessão avisa que o projeto não tem stack e sugere o kickoff. Descreva a ideia com o máximo de números que tiver:

```text
/dev-squad:kickoff Serviço que concilia vendas de lojistas com extratos de adquirentes;
pico de 2k TPS; p99 < 150 ms; PCI-DSS; 4 devs (2 Java, 2 Python); MVP em 8 semanas
```

### 2.2 As fases e o que você aprova

| Fase | Quem trabalha | Arquivo gerado | O que você decide |
|---|---|---|---|
| 0 Intake | product-analyst | `docs/product/brief.md` + `requirements.json` | Se os números, as premissas e os requisitos (com ID) estão certos |
| 0b UX | ux-designer (se houver interface) | `docs/ux/` | Jornadas, telas e critérios de acessibilidade |
| 1 Stack | solutions-architect + data-engineer | `docs/adr/0001-escolha-de-stack.md` | Aceitar a stack (vê a matriz e a sensibilidade) |
| 2 Arquitetura | solutions-architect + data-engineer | `docs/architecture/overview.md` | Diagrama e trade-offs |
| 3 Ameaças | security-engineer | `docs/security/threat-model.md` | Ameaças altas e mitigações |
| 4 Bootstrap | skill bootstrap-stack | `.claude/stack.json`, CI, Dockerfile, linters | Aprovar o gerador do esqueleto e a instalação de ferramentas |
| 4b Contratos | solutions-architect (se houver API/eventos) | `<serviço>/api/openapi.yaml`, `asyncapi.yaml` | Operações e eventos, e qual requisito cada um atende |
| 5 Roadmap | tech-lead + qa + sre | `docs/plan/roadmap.md` + `backlog.json` | Marcos e tarefas |
| 5b Operação | sre-platform | `docs/ops/slos.json`, alertas, runbooks | SLOs e error budget (seção 5.4) |
| 5c Qualidade | qa-engineer | `docs/quality/load.json`, `tests/load/` | Pico de RPS e fluxos de carga (seção 5.5) |
| 5d Plataforma | sre-platform + data-engineer | `deploy/helm/`, `infra/terraform/platform/` | Canary, limite de aborto e migrações (seção 5.6) |
| 6 GitHub | skills setup-github e sync-github | workflows, issues | Parte 3 deste guia |

Cada fase para e pede sua aprovação. Se você interromper, `/dev-squad:kickoff` retoma da primeira fase incompleta.

**Antes da fase 6, ajuste o Dockerfile:** o bootstrap gera um Dockerfile por stack com um ponto de entrada padrão. Confira o valor certo para o seu serviço:
- Go: `APP_CMD`, por padrão `./cmd/server`.
- Rust: `BIN_NAME`.
- Python: `APP_MODULE`.
- Node: `dist/index.js`.

### 2.3 Trabalhar sem GitHub (opcional)

Para cada tarefa, peça o plano e a implementação com TDD e, antes do commit, rode a revisão do time:
```text
/dev-squad:squad-review
```
O veredito é **Aprovado**, **Aprovado com ressalvas** ou **Mudanças necessárias**, e vem com uma tabela de achados.

### 2.4 Requisitos com ID, UX e contratos de API

**Requisitos com ID.** Na fase 0, o `product-analyst` grava, além do brief, `docs/product/requirements.json`: cada requisito com ID estável (`RF-001` funcional, `RNF-001` não funcional), prioridade (*must/should/could*) e critérios de aceite. O ID segue para o backlog (`"requirements": ["RF-001"]` na tarefa), para a issue (seção **Requisitos**) e para os testes, que citam o ID no nome ou num comentário (`test_rf_001_registra_webhook`, `// RF-001`).

**Rastreabilidade.** `/dev-squad:traceability` mostra, requisito por requisito, as tarefas/issues e a evidência (teste, SLO, teste de carga ou laudo manual) e grava `docs/plan/traceability.md`. No GitHub, o check `traceability` falha se uma tarefa ou teste cita ID que não existe, ou se um requisito *must* ficou sem tarefa. Antes do release, ligue `"enforce_tests": true`: a partir daí, requisito *must* sem evidência também falha.

**UX (se o produto tem interface).** Na fase 0b, o `ux-designer` escreve em `docs/ux/` as jornadas, as telas com todos os estados (vazio, carregando, erro, sucesso, sem permissão) e os critérios de acessibilidade WCAG 2.2 AA. Esses critérios viram requisitos `RNF` testáveis.

**Contratos antes do código.** Na fase 4b, para cada serviço com API ou eventos:
```text
/dev-squad:api-design go-services-api            # OpenAPI
/dev-squad:api-design go-services-api --asyncapi # e eventos
```
O contrato nasce em `<serviço>/api/openapi.yaml` (e `asyncapi.yaml`) com os padrões do time: versão no path (`/v1`), paginação por cursor, `Idempotency-Key` em criação, erros em Problem Details (RFC 9457) e eventos versionados com `event_id` para deduplicação. O `.spectral.yaml` na raiz verifica esses padrões. No pipeline:
- PR: `contract / lint` (Spectral) e `contract / <dir>` (oasdiff para OpenAPI; `asyncapi diff` + gate para eventos);
- staging: o `verify-staging` roda o Schemathesis contra o OpenAPI do serviço. Por padrão só `GET`/`HEAD`; `gh variable set CONTRACT_FUZZ_WRITES --body true` libera escrita, se o staging aguenta dados descartáveis.

### 2.6 Front-end web (stack `nextjs`)

Se o ADR escolher React + Next.js para a interface, o bootstrap (`nextjs@web`, por exemplo) cuida do resto depois do `create-next-app`:
- `next.config.ts` ganha `output: "standalone"` (imagem mínima com `node server.js`), sem `X-Powered-By` e com headers de segurança; `<html lang="pt-BR">`;
- `/livez` e `/readyz`, e a métrica de SLO por rota. O Next carrega o módulo `http` antes da instrumentação do OpenTelemetry, então o kit gera a métrica a partir do span de cada requisição;
- CI do front: ESLint + tsc → Vitest com cobertura → build → Playwright em desktop e mobile com axe (WCAG 2.x A/AA) → Lighthouse CI (acessibilidade 1,0, performance ≥ 0,9, LCP ≤ 2,5 s, CLS ≤ 0,1).

Rode localmente o mesmo que o CI:
```bash
npm run build && cp -r public .next/standalone/ && cp -r .next/static .next/standalone/.next/
npx playwright test          # sobe o build standalone e testa; relatório em playwright-report/
npx lhci autorun             # relatórios em .lighthouseci/reports (nunca em armazenamento público)
```
Cada tela nova entra na lista `PAGES` de `e2e/a11y.spec.ts`. O axe pega parte dos problemas; os critérios de `docs/ux/a11y.md` que exigem julgamento (ordem de foco, leitor de tela, clareza dos textos) seguem manuais.

### 2.5 Ambiente idêntico para o time: devcontainer

O bootstrap cria `.devcontainer/devcontainer.json` com as toolchains das stacks, Docker (para Testcontainers), kubectl, Helm 4, Terraform, tflint, pre-commit e o Claude Code, nas mesmas versões do CI. No VS Code ou Cursor: **Reopen in Container**. No terminal: `devcontainer up --workspace-folder .` (CLI `@devcontainers/cli`). A configuração do Claude Code fica num volume, então sobrevive a rebuilds do container.

---

## Parte 3: ligar o projeto ao GitHub

### 3.1 Publicar o kit num repositório (uma vez)

As GitHub Actions instalam o plugin a partir de um repositório. Crie um repositório e envie a pasta do kit:

```bash
cd claude-dev-workspace
git init && git add -A && git commit -m "chore: dev-workspace v3"
gh repo create <sua-org>/dev-workspace --public --source . --push
```
O kit não contém segredos. Um repositório **público** é o caminho mais simples, porque as Actions do projeto precisam conseguir cloná-lo. Se ele precisar ser privado, confirme antes que a Action consegue acessá-lo.

### 3.2 Criar o repositório do projeto

```bash
cd meu-servico
gh repo create <sua-org>/meu-servico --private --source . --push
```
Você precisa ser **admin** do repositório.

### 3.3 Etapa 1: arquivos e configuração, ainda sem proteção de branch

No Claude Code, dentro do projeto:
```text
/dev-squad:setup-github https://github.com/<sua-org>/dev-workspace.git
```
A skill roda o `setup_github.py` com `--no-ruleset`. Primeiro ela simula e mostra o que vai fazer, depois aplica:
- workflows em `.github/workflows/`, templates de issue e PR, `deploy/deploy.sh` e configuração do release-please;
- no GitHub: labels, merge só por squash, permissão padrão de leitura para o `GITHUB_TOKEN` e os ambientes `staging` e `production` (este com você como revisor obrigatório).

**O que você deve ver:** a lista de arquivos criados e, no fim, `secrets ausentes:` e `variáveis ausentes:`. Isso é esperado; o próximo passo resolve.

### 3.4 Credenciais

**A) Token do Claude para as Actions.** Dentro do Claude Code, no repositório do projeto:
```text
/install-github-app
```
Se preferir fazer à mão: `claude setup-token` e depois `gh secret set CLAUDE_CODE_OAUTH_TOKEN`. Cole o token quando o `gh` pedir, nunca no chat.

PRs do Dependabot só enxergam os *Dependabot secrets*. Grave o mesmo token lá também, ou o `squad-review` (obrigatório) falha nesses PRs:
```bash
gh secret set CLAUDE_CODE_OAUTH_TOKEN --app dependabot
```

**B) GitHub App do squad (recomendada).** Por que ela é necessária:
- PRs abertos com o `GITHUB_TOKEN` padrão não disparam o CI.
- Você não consegue aprovar um PR aberto em seu próprio nome.

Como criar:
1. GitHub → **Settings → Developer settings → GitHub Apps → New GitHub App**. Se o repositório for de uma organização, faça isso nas settings da organização.
2. Nome: `<sua-org>-dev-squad`. Homepage: a URL do repositório. **Desmarque o Webhook (Active).**
3. **Repository permissions:** Contents, Issues e Pull requests em *Read and write*. Metadata em *Read-only* já vem marcado.
4. Crie a App, anote o **Client ID** (a action `create-github-app-token` v3 descontinuou o App ID) e gere uma **private key**. O navegador baixa um arquivo `.pem`.
5. **Install App** → instale só no repositório do projeto.
6. Grave as credenciais e apague a chave local:
   ```bash
   gh variable set SQUAD_APP_CLIENT_ID --body <CLIENT_ID>   # "Client ID" na página da App (o App ID numérico foi descontinuado na action)
   gh secret set SQUAD_APP_PRIVATE_KEY < ~/Downloads/<arquivo>.pem
   rm ~/Downloads/<arquivo>.pem
   ```

**C) Destino do deploy e staging (pode ficar para a parte 5).** Hoje o kit suporta `kubernetes` (pronto) e `custom` (você escreve `deploy/deploy-custom.sh`). Enquanto `DEPLOY_TARGET` não existir, o pipeline faz build, scan e publicação da imagem, mas pula os deploys.

### 3.5 Primeiro PR, com os workflows

Peça ao Claude: *"crie a branch chore/github-pipeline, faça commit dos arquivos gerados e abra o PR"*. No PR, os checks `ci / <stack>`, `security / secrets`, `security / sast`, `pr-title` e `squad-review` devem rodar e ficar verdes. Corrija o que falhar e faça o merge.

### 3.6 Etapa 2: proteger a branch

Depois do merge, rode de novo:
```text
/dev-squad:setup-github https://github.com/<sua-org>/dev-workspace.git
```
Agora sem `--no-ruleset`. A skill aplica o ruleset **"dev-squad: branch padrão"** com:
- os checks acima como obrigatórios;
- uma aprovação humana do **último push**;
- conversas resolvidas;
- histórico linear;
- bloqueio de force push e de exclusão da branch.

### 3.7 Publicar o roadmap como issues

```text
/dev-squad:sync-github
```
A skill simula primeiro (milestones, épicos e tarefas com labels `role:*` e `size:*`, critérios de aceite e dependências) e só cria as issues depois do seu OK. Se ainda não existir `docs/plan/backlog.json`, ela pede ao tech-lead para gerá-lo.

---

## Parte 4: primeira issue implementada pelo agente

1. **Escolha uma tarefa pronta:** tamanho P ou M, sem dependência em aberto e com critérios de aceite claros.
2. **Leia a issue e aplique a label `squad:implement`.** Quem aplica a label atesta o conteúdo, porque o texto da issue vira instrução para o agente.
3. **Acompanhe em Actions → squad-implement.** A label muda para `squad:in-progress`. O agente lê a issue, escreve os testes primeiro, implementa, roda build, test, lint e audit e faz commit. O workflow faz o push e abre o PR com `Closes #N`.
4. **No PR,** os checks rodam e o `squad-review` comenta o veredito, com comentários inline nos achados.
5. **Ajustes:** comente no PR, por exemplo `@claude corrija os bloqueantes`. O agente faz commit na mesma branch e os checks rodam de novo.
6. **Revise e aprove.** Como o ruleset exige aprovação do último push, cada correção do agente pede uma nova aprovação sua.
7. **Faça o merge (squash).** O título do PR vira o commit e define a versão.

Se o agente não conseguir concluir, a issue recebe `squad:blocked` e um comentário com o motivo e o que falta na issue. Ajuste a issue e aplique `squad:implement` de novo.

Para trabalhar localmente em vez do GitHub Actions: `/dev-squad:implement-issue <N>`. Nesse modo, o agente pergunta antes de fazer push e abrir o PR.

---

## Parte 5: release e deploy

### 5.1 Como a entrega funciona

Cada merge na `main` dispara o `delivery.yml`, que faz:
1. **release-please:** abre ou atualiza o PR de release, com changelog e versão calculados a partir dos títulos dos PRs;
2. **build da imagem**, com scan do Trivy, que falha em vulnerabilidade HIGH ou CRITICAL com correção disponível e em licença *forbidden* ou *restricted*;
3. **SBOM** guardado como artefato;
4. **push** para o GHCR e **assinatura** com cosign;
5. **deploy em staging**, automático, se `DEPLOY_TARGET` estiver definido;
6. **verificação do staging** (`verify-staging`): smoke E2E e carga com k6, com thresholds tirados dos SLOs, e DAST passivo com o ZAP. Detalhes na seção 5.5.

Ao fazer merge do PR de release, roda o job de **produção** (só se o `verify-staging` passou): ele fica aguardando a sua aprovação no ambiente `production` e então promove a mesma imagem, pelo digest, com a tag da versão.

### 5.2 Configurar Kubernetes

**1. Plataforma do cluster (uma vez por cluster).** Gere o Terraform e os charts (seção 5.6) e rode o workflow `infra` manualmente (**Actions → infra → Run workflow**, escolha o ambiente). Ele faz `plan`, mostra o plano no resumo do job e só aplica depois da sua aprovação no environment `platform-<ambiente>-apply`. Instala:
- namespace do ambiente com Pod Security `restricted` (os charts gerados cumprem);
- kube-prometheus-stack (Prometheus Operator, Alertmanager, Grafana);
- Argo Rollouts (canary).

O cluster em si, DNS, TLS, ingress e banco ficam com você ou com o Terraform do seu provedor. Credencial de administrador, só nos environments da plataforma:
```bash
base64 -w0 kubeconfig-admin-staging.yaml | gh secret set PLATFORM_KUBE_CONFIG --env platform-staging-plan
base64 -w0 kubeconfig-admin-staging.yaml | gh secret set PLATFORM_KUBE_CONFIG --env platform-staging-apply
# repita para production; macOS: troque "base64 -w0 <arquivo>" por "base64 -i <arquivo>"
```

**2. Credencial do pipeline de deploy (mínima, por namespace).**
```bash
kubectl -n staging apply -f deploy/rbac/ci-deployer.yaml
kubectl -n staging create token ci-deployer --duration=8760h   # monte um kubeconfig com este token
gh variable set DEPLOY_TARGET --body kubernetes
base64 -w0 kubeconfig-ci-staging.yaml | gh secret set KUBE_CONFIG --env staging
base64 -w0 kubeconfig-ci-prod.yaml    | gh secret set KUBE_CONFIG --env production
gh variable set SMOKE_URL --env staging    --body https://staging.exemplo.com/readyz   # opcional
```
O namespace é `K8S_NAMESPACE` ou, sem essa variável, o nome do ambiente. Se o pacote do GHCR for privado, crie um `imagePullSecret` e liste-o em `imagePullSecrets` no `values.yaml`.

**3. Como o deploy acontece.** Com `deploy/helm/<serviço>/Chart.yaml`, o `deploy/deploy.sh` usa Helm 4:
1. roda as **migrações** como hook antes de tudo; se falharem, nada novo sobe e o Helm volta ao release anterior;
2. inicia o **canary** (Argo Rollouts): 20% dos pods, 2 min, 50%, 3 min, 100%. Em paralelo, a análise consulta o Prometheus com os SLIs dos SLOs;
3. se a análise reprovar (ex.: mais de 1% de 5xx com SLO de 99,9%), o Argo **aborta e volta para a versão estável**, e o script faz `helm rollback`. O job fica vermelho;
4. depois do canary, roda o smoke test.

Sem chart, o script continua no modo antigo (`kubectl set image` no Deployment `<serviço>`).

### 5.3 Outro destino (ECS, Cloud Run, Fly, VM)

Defina `DEPLOY_TARGET=custom` e crie um `deploy/deploy-custom.sh` executável, que recebe `<ambiente> <imagem@digest> <serviço>`. Peça ao agente `sre-platform` para escrevê-lo e registre a decisão num ADR. Prefira credenciais de curta duração, como OIDC do provedor de nuvem, em vez de chaves fixas.

### 5.4 Operação: SLOs, alertas e incidentes

**Pré-requisitos no cluster** (o time de plataforma instala uma vez):
- **kube-prometheus-stack:** Prometheus Operator mais Grafana com o sidecar de dashboards.
- **OpenTelemetry Collector** exportando para o Prometheus.

**Defina os SLOs a partir do brief:**
```text
/dev-squad:setup-observability
```
O `sre-platform` propõe disponibilidade e latência por serviço, mostra o error budget em minutos por mês e escreve `docs/ops/slos.json` depois da sua aprovação. A partir dele, o gerador cria três coisas:
- `deploy/observability/<serviço>-slo-rules.yaml`: alertas **multi-janela por burn rate**. O crítico aciona o plantão quando o budget de 30 dias acabaria em horas; o aviso abre ticket quando o consumo está acima do previsto. Há também um alerta de **métrica ausente**.
- `deploy/observability/<serviço>-dashboard.yaml`: dashboard no Grafana com budget restante, RPS, erros, latência p50/p95/p99 e burn rate.
- `docs/ops/runbooks/<serviço>.md`: runbook por alerta. Cada alerta traz o link para ele.

O `deploy/deploy.sh` aplica esses manifests a cada deploy.

**Limite de latência e buckets.** O limite de um SLO de latência precisa coincidir com um limite de bucket do histograma do OpenTelemetry: 0,1 s, 0,25 s, 0,5 s e assim por diante. Um requisito de 150 ms exige escolher 0,1 ou 0,25, ou configurar buckets próprios. O gerador recusa valores fora disso, para o alerta não calcular errado sem ninguém perceber.

**Depois do primeiro deploy em staging,** confirme que o alerta `...MetricAbsent` **não** dispara. Se disparar, a instrumentação não está chegando: veja a seção *Observabilidade* das regras da sua stack.

**Quando um alerta disparar:**
```text
/dev-squad:incident <nome do alerta e o que você está vendo>
```
O agente classifica a severidade, propõe **mitigar primeiro** (rollback, se houver deploy recente) e só executa com a sua confirmação. Ele também registra a timeline numa issue `incident` e rascunha a comunicação. Depois:
```text
/dev-squad:incident postmortem <número da issue>
```
Isso gera um postmortem sem culpados em `docs/ops/postmortems/`, com as ações virando issues.

### 5.5 Gates de qualidade: carga, E2E, DAST, contrato e cobertura

Depois dos SLOs (5.4), no Claude Code do projeto:
```text
/dev-squad:quality-gates
```
O `qa-engineer` lê o brief e propõe o roteiro de carga: o RPS de pico, os fluxos críticos com peso e o status esperado de cada requisição. Você aprova a tabela. Ele grava `docs/quality/load.json` e gera:
- `tests/load/<serviço>.js`: roteiro k6 com dois perfis. O `smoke` faz cada requisição uma vez e todas as checagens precisam passar. O `load` sobe até o RPS de pico, e os thresholds vêm dos SLOs (disponibilidade 99,9% vira `http_req_failed < 0,1%`; latência p99 < 250 ms na rota do SLO vira o mesmo limite no k6);
- `.zap/rules.tsv`: o que o ZAP trata como falha (cookies sem `Secure`/`HttpOnly`/`SameSite`, headers de segurança, vazamento de erro e de PII). O arquivo é seu.

Configure no GitHub:
```bash
gh variable set STAGING_URL --body https://staging.exemplo.com
gh secret set STAGING_TOKEN        # opcional: token de teste para rotas autenticadas; cole quando o gh pedir
```

O que cada gate cobre:

| Gate | Quando roda | Falha quando |
|---|---|---|
| Cobertura (`ci / <serviço>`) | PR | linhas abaixo do mínimo do bootstrap (`--coverage-min`, padrão 80%) |
| Contrato (`contract / <dir>`) | PR, se houver `openapi.yaml` | mudança incompatível na spec (oasdiff, nível ERR) |
| IaC, licenças, pins (`security / *`) | PR | misconfig HIGH/CRITICAL; licença proibida; action sem SHA |
| Smoke + carga + ZAP (`delivery / verify-staging`) | após o deploy em staging | checagem falha, threshold do SLO estoura ou regra FAIL do ZAP |

Teste local do roteiro (com o k6 instalado): `k6 run -e BASE_URL=http://localhost:8080 -e K6_PROFILE=smoke tests/load/<serviço>.js`.

### 5.6 Plataforma e release como código

No Claude Code do projeto, depois dos SLOs (5.4):
```text
/dev-squad:setup-platform
```
O `sre-platform` confirma com você a estratégia (canary ou rolling), os passos, o limite de aborto e se há migrações, e gera:

| Arquivo | O que é | De quem é |
|---|---|---|
| `deploy/helm/<serviço>/` (Chart, templates, schema) | Rollout ou Deployment endurecido (UID numérico, read-only, sem capabilities), HPA, PDB, NetworkPolicy, hook de migração, análise do canary | do kit (regenerado) |
| `deploy/helm/<serviço>/values*.yaml` | porta, probes, recursos, réplicas, passos do canary, comando de migração | seu |
| `deploy/rbac/ci-deployer.yaml` | ServiceAccount e Role mínimas do pipeline | seu |
| `infra/terraform/platform/` | namespaces, kube-prometheus-stack, Argo Rollouts, estado no próprio cluster | do kit (`.tf`); seu (`*.tfvars`, `backend-*.hcl`) |

Depois, rode `setup-github` de novo: ele gera o `infra.yml`, cria os environments da plataforma e torna `infra / validate` obrigatório.

**Migrações sem incidente.** Durante o canary e num rollback, a versão anterior roda contra o schema novo. Por isso toda migração é *expand/contract*: adicione (coluna nullable, tabela nova), migre os dados em lotes e só remova o antigo num release seguinte. O `data-engineer` bloqueia na revisão uma migração que renomeia ou remove coluna no mesmo release do código.

**Actions fixadas por SHA.** Todo workflow gerado usa `uses: dono/action@<sha> # vX.Y.Z`. Tag de action pode ser movida para código malicioso; o SHA não. O Dependabot atualiza SHA e comentário juntos. Para impor isso no repositório inteiro, ative **Settings → Actions → General → Require actions to be pinned to a full-length commit SHA**.

---

## Parte 6: evoluir o sistema

### 6.1 Dependências
O Dependabot abre PRs semanais agrupados (minor + patch por ecossistema), com título `chore(deps): ...` e uma espera de 7 dias depois de cada versão publicada (atualizações de segurança não esperam). Em cada PR:
- o workflow `deps` aplica rótulos `deps:patch|minor|major` e `deps:prod|dev|indireta`;
- o `squad-review` faz a triagem de risco: lê o changelog, procura no código o uso do que mudou e marca Bloqueante se o código usa uma API removida.

Auto-merge é opcional: `gh variable set DEPS_AUTOMERGE --body patch` (ou `minor`). Mesmo assim o merge só acontece depois dos checks e da aprovação humana exigida pelo ruleset.

### 6.2 Dívida técnica
`/dev-squad:tech-debt` levanta a dívida com evidência (postmortems, arquivos com mais bugs, TODOs) e registra cada item em `docs/evolution/debt.json` com **juros** (quanto custa carregar) e **principal** (quanto custa pagar). A prioridade é juros ÷ principal. No código, o marcador cita o item: `TODO(DEBT-007): ...`. O check `evolution` falha se um marcador cita item inexistente ou já pago.

### 6.3 Descontinuar uma API, evento ou serviço
`/dev-squad:deprecate GET /v1/relatorios`. O agente não remove direto:
1. mede quem ainda usa;
2. registra em `docs/evolution/deprecations.json` com datas de descontinuação e de *sunset*, substituto e dono, e escreve o ADR;
3. marca a operação no contrato (`deprecated: true` + `x-sunset`) e põe nas respostas os headers `Deprecation` e `Sunset` (RFC 9745 e RFC 8594);
4. só remove quando o tráfego zerou.

O check `evolution` avisa a 30 dias do sunset e falha quando ele vence sem remoção (remova ou adie com nova data no ADR).

### 6.4 Métricas de entrega (DORA)
O workflow `dora` publica toda segunda-feira, na issue **Métricas DORA**, as cinco métricas dos últimos 28 dias comparadas com os 28 anteriores: frequência de deploy, lead time da mudança, tempo de recuperação, taxa de falha de mudança e taxa de retrabalho. Para os números serem verdadeiros: deploy em produção só pelo pipeline, e incidente causado por deploy com os labels `incident` + `causa:deploy`. `/dev-squad:delivery-metrics` lê os números e propõe onde atacar.

### 6.5 Custo
O Terraform da plataforma instala o OpenCost no mesmo Prometheus. Preencha `team` e `costCenter` no `values.yaml` de cada serviço para ver custo por time. `/dev-squad:finops` mostra o custo por serviço e propõe *rightsizing* a partir do uso real (p95 de CPU, máximo de memória em 14 dias), por PR nos values, nunca `kubectl edit`.

## Parte 7: manter o kit

### 7.1 Outras máquinas e colegas
```bash
git clone https://github.com/<sua-org>/dev-workspace.git && cd dev-workspace
./install.sh --marketplace <sua-org>/dev-workspace
```

### 7.2 Atualizar o kit
1. Faça a alteração e suba o `version` em `plugins/dev-squad/.claude-plugin/plugin.json`.
2. Rode `python3 -m pytest` e `claude plugin validate ./plugins/dev-squad`, e faça commit e push. O `kit-ci.yml` roda essas checagens no PR.
3. Em cada máquina:
   ```bash
   claude plugin marketplace update dev-workspace
   claude plugin update dev-squad@dev-workspace     # depois reinicie o Claude Code
   ```
4. Nos projetos, rode `/dev-squad:setup-github` de novo para atualizar os workflows. Arquivos dos quais você removeu a linha `managed-by: dev-squad` são preservados.

### 7.3 Evals (antes de adotar uma mudança importante)
```bash
cd plugins/dev-squad
claude plugin eval . --trust-plugin --scaffold --allow-tools Bash Write Edit --max-cost-usd 15
```
São 8 casos com threshold sugerido de 0,8. O relatório HTML fica em `evals/results/`. O `kit-ci.yml` também roda os evals toda semana, desde que o secret `ANTHROPIC_API_KEY` esteja configurado no repositório do kit.

### 7.4 Desinstalar
```bash
claude plugin uninstall dev-squad@dev-workspace
claude plugin marketplace remove dev-workspace
```
Para voltar a configuração global ao estado anterior, copie de volta `settings.json` e `CLAUDE.md` de `~/.claude/backups/dev-workspace-<data>/`.

---

## Solução de problemas

| Sintoma | Causa provável | O que fazer |
|---|---|---|
| `dev-squad` não aparece em `/plugin` | Claude Code aberto durante a instalação | `/reload-plugins` ou reinicie |
| Check `squad-review` falha com "sem resultado" | Secret do Claude ausente ou inválido | Passo 3.4 A; veja o log do job |
| O PR do agente não dispara CI | Sem GitHub App: o PR foi aberto com o `GITHUB_TOKEN` | Passo 3.4 B. Até lá, feche e reabra o PR manualmente |
| Você não consegue aprovar o PR do agente | O PR foi aberto com o seu PAT, ou seja, o autor é você | Use a GitHub App (3.4 B) |
| `falhou: ruleset` ou "revisor obrigatório indisponível" | Repositório privado em plano sem esse recurso | Torne o repositório público, mude de plano ou proteja manualmente; o setup avisa |
| PR dos workflows bloqueado por check que nunca roda | Ruleset aplicado antes do merge dos workflows | Rode a etapa 1 com `--no-ruleset`; aplique o ruleset só depois do merge |
| A Action não instala o plugin | Repositório do kit privado ou URL errada | Passo 3.1; confira a URL HTTPS passada ao setup |
| Issue foi para `squad:blocked` | Faltam critérios de aceite, a tarefa é G, há dependência aberta ou o agente viu instrução suspeita | Leia o comentário na issue, ajuste e aplique a label de novo |
| Build falha no scan do Trivy | Vulnerabilidade HIGH ou CRITICAL corrigível, ou licença proibida, na imagem | Atualize a imagem base ou a dependência; para licença, troque a dependência ou ajuste `trivy.yaml` com justificativa |
| `verify-staging` falha em "Pré-condições" | `STAGING_URL` não definida ou `tests/load/<serviço>.js` ausente | Seção 5.5 |
| Carga falha no threshold de latência | Regressão real, staging subdimensionado ou `target_rps` acima do pico do brief | Compare com o run anterior; se o staging for menor que produção, documente a proporção e ajuste o `target_rps` com ADR, nunca o SLO às escondidas |
| ZAP falha na regra 10035 (HSTS) | Staging sem HTTPS | Ponha TLS no staging ou troque a regra para `WARN` em `.zap/rules.tsv`, com o motivo |
| `contract / *` falha | Campo removido, tipo mudado ou parâmetro novo obrigatório | Torne a mudança compatível ou crie nova versão da API (`/v2`) com ADR |
| `traceability` falha | Teste ou tarefa cita ID inexistente, requisito *must* sem tarefa ou, com `enforce_tests`, sem evidência | `/dev-squad:traceability` lista o que falta e propõe a correção |
| `contract / lint` falha | Contrato fora dos padrões (versão no path, kebab-case, erro sem problem+json, `operationId` faltando) | A anotação no PR aponta a linha; corrija o contrato, não a regra |
| `contract / <dir> (asyncapi)` falha com "unclassified" | Tipo ou campo do payload de evento mudou | Publique num canal `.v2` em paralelo; se todo consumidor aceita a mudança, aplique o label `contrato-revisado` |
| Schemathesis falha no `verify-staging` | A implementação diverge do contrato (status não documentado, 5xx com entrada inválida, schema da resposta) | O relatório JUnit no log mostra a requisição para reproduzir; corrija o código ou o contrato |
| Build do Next falha em `next/font/google` | Sem acesso a fonts.googleapis.com no build (rede restrita) | Use `next/font/local` com os arquivos no repositório (recomendado pelas regras da stack) |
| `npm i` falha com ERESOLVE em `@types/node` | O create-next-app fixa `@types/node` ^20; o Vitest 5 exige 22+ | `npm i -D -E @types/node@24` (o comando `init` do kit já faz) |
| Lighthouse reprova acessibilidade < 1 ou LCP | Regressão real de UX ou performance | Relatório em `.lighthouseci/reports` (artefato do job); corrija a página, não o orçamento |
| `squad-review` falha só em PRs do Dependabot | O token do Claude não está nos Dependabot secrets | `gh secret set CLAUDE_CODE_OAUTH_TOKEN --app dependabot` |
| `pr-title` falha em PR do Dependabot | `dependabot.yml` antigo, sem `commit-message` | Acrescente `commit-message: {prefix: chore, include: scope}` em cada entrada |
| `evolution` falha com "sunset vencido" | Descontinuação passou da data sem remoção | Remova (skill `deprecate`, passo 4) ou adie com nova data e ADR atualizado |
| Métricas DORA vazias | Nenhum deploy no environment `production` pelo `delivery.yml` | Os números começam no primeiro deploy pelo pipeline |
| `security / pins` falha | Workflow com `uses: ...@vX` | `pinact run` ou troque pela forma `@<sha> # vX.Y.Z` |
| `ci / <serviço>` falha na cobertura | Código novo sem teste | Escreva os testes; baixar o mínimo exige ADR |
| Deploy pulado | `DEPLOY_TARGET` não definido | Parte 5 |
| `helm upgrade falhou` com hook | Migração falhou | `kubectl -n <ns> logs job/<serviço>-migrate`; corrija a migração (o release anterior continua no ar) |
| Canary `Degraded` e rollback | A análise reprovou (erro ou latência acima de 10 × budget) ou os pods não ficaram prontos | `kubectl argo rollouts get rollout <serviço> -n <ns>` e o painel do serviço; compare canary e estável |
| Pod recusado por Pod Security | Container precisa de algo fora do perfil `restricted` (root, escrita fora de `/tmp`) | Ajuste a imagem; não afrouxe o namespace |
| `helm` reclama de recurso existente | Deployment criado à mão antes do chart | Remova numa janela combinada ou adote-o com as anotações `meta.helm.sh/release-name`/`release-namespace` |
| `infra / plan` sem credencial | `PLATFORM_KUBE_CONFIG` ausente no environment `platform-<amb>-plan` | Seção 5.2, passo 1 |
| `rollout status` falha e o job reverte | Pod não fica pronto, a imagem não é baixada, ou o nome do Deployment ou do container difere do slug | `kubectl describe` no namespace; confira o passo 5.2 |
| `observability.py` recusa o SLO de latência | O limite não é um bucket do histograma | Use o bucket sugerido ou configure buckets próprios e liste-os em `metrics.buckets` |
| Alerta `...MetricAbsent` disparando | Instrumentação ausente, `OTEL_SERVICE_NAME` diferente do serviço ou métrica com outro nome (ex.: Micrometer no Spring) | Seção *Observabilidade* de `.claude/stacks/<id>.md`; ajuste `selector` ou `metrics` em `slos.json` |
| PrometheusRule não aparece no Prometheus | `ruleSelector` não casa os labels | Ajuste `prometheus_rule_labels` em `slos.json` (padrão `release: kube-prometheus-stack`) |
| Hook bloqueou um comando legítimo | Padrão amplo demais no `guard_bash` | Rode o comando você mesmo, ou ajuste a regra no kit e suba a versão |
| Eval com Bash recusado no Linux | Sem sandbox | `sudo apt install bubblewrap socat` |

Ainda travado? Peça ao Claude no próprio projeto, por exemplo: *"diagnostique por que o check squad-review falhou no PR #12"*. Ele usa os logs do `gh` e a skill `superpowers:systematic-debugging`.
