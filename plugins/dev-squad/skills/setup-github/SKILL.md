---
name: setup-github
description: Liga o projeto ao GitHub como pipeline completa — workflows do time (implementação por label, revisão multi-papel como check obrigatório, @claude), Conventional Commits, release automático, build com scan/SBOM/assinatura, deploy em staging e produção com aprovação, labels, ruleset e environments. Use após o bootstrap da stack ou quando pedirem CI/CD, integração com GitHub ou proteção de branch.
argument-hint: "[url do marketplace dev-workspace]"
---

# Setup do GitHub

Script: `${CLAUDE_PLUGIN_ROOT}/scripts/setup_github.py`. Execute com o agente `sre-platform` revisando a configuração de entrega.

## 0. Pré-requisitos (verifique, não suponha)
- `.claude/stack.json` existe e cada stack tem `Dockerfile` (gerado pelo bootstrap). Ajuste o Dockerfile ao entrypoint real (`APP_CMD`, `BIN_NAME`, `APP_MODULE`, `dist/index.js`) antes de seguir.
- `gh auth status` com permissão de **admin** no repositório; repositório no GitHub (`gh repo view`).
- URL do marketplace dev-workspace (`$ARGUMENTS` ou pergunte). As Actions precisam conseguir cloná-lo: o caminho mais simples é um repositório público, já que o kit não contém segredos.

## 1. Etapa 1: arquivos e configuração sem proteção de branch
```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/setup_github.py" --dir . --marketplace-url <url> --no-ruleset --dry-run
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/setup_github.py" --dir . --marketplace-url <url> --no-ruleset --json
```
Mostre arquivos criados ou mantidos, configurações remotas aplicadas e o que falhou.

## 2. Credenciais (o usuário faz; você orienta e verifica só os nomes)
Para cada item de `missing_secrets`/`missing_variables`:
- `CLAUDE_CODE_OAUTH_TOKEN` (ou `ANTHROPIC_API_KEY` com `--auth api-key`): rodar `/install-github-app` no Claude Code, ou `claude setup-token` + `gh secret set`.
- `SQUAD_APP_CLIENT_ID` (variável) + `SQUAD_APP_PRIVATE_KEY` (secret): uma GitHub App própria com Contents, Issues e Pull requests em read/write, instalada no repositório. É ela que faz o push e abre o PR, para que o CI dispare e para que você possa aprovar PRs do agente (você não aprova PR aberto em seu nome). Sem ela, o workflow cai para `GITHUB_TOKEN` e o CI não roda sozinho nos PRs do agente.
- `DEPLOY_TARGET` (variável: `kubernetes` ou `custom`), `K8S_NAMESPACE`/`SMOKE_URL` (opcionais) e o secret `KUBE_CONFIG` **por environment** (staging e production). Prefira credenciais de curta duração (OIDC do provedor de nuvem) quando possível; `deploy/deploy.sh` é o ponto de extensão.
Nunca peça para o usuário colar um segredo no chat.

## 3. Primeiro PR
Crie a branch `chore/github-pipeline`, faça commit dos arquivos gerados e abra o PR (com confirmação do usuário). Confira que `ci / <stack>`, `security / *`, `pr-title` e `squad-review` rodam. Corrija até ficarem verdes.

## 4. Etapa 2: proteção de branch (após o merge)
Rode de novo **sem** `--no-ruleset`. O ruleset exige os checks acima, 1 aprovação humana do último push e histórico linear.

## 5. Explique o fluxo resultante
issue com `squad:implement` → PR do agente → CI + squad-review → `@claude` para ajustes → sua aprovação → merge (squash, título Conventional) → release-please abre o PR de release → staging automático → ao fazer merge do PR de release, a produção espera sua aprovação no environment `production`.
