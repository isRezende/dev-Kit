---
name: bootstrap-stack
description: Ativa no projeto a(s) stack(s) decidida(s) no ADR — gera o esqueleto com o gerador oficial, instala regras da stack, permissões, linters, CI, dependabot, pre-commit e LSP, e valida build e testes. Use após a decisão de stack, ou quando o usuário pedir para configurar/ativar uma stack (Go, Rust, JVM, TypeScript/Node, Python) num repositório, inclusive monorepo poliglota.
argument-hint: "<stack>[@subdir] ..."
---

# Bootstrap da stack

Script: `${CLAUDE_PLUGIN_ROOT}/scripts/bootstrap_stack.py` (idempotente; nunca sobrescreve arquivos do usuário).

## 1. Determine as stacks
Ordem de precedência: `$ARGUMENTS` → seção **Bootstrap** do ADR mais recente em `docs/adr/` → pergunte. Formato: `id` ou `id@subdir` (monorepo). IDs válidos: `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bootstrap_stack.py" --list`.
Se a stack escolhida não estiver no catálogo, diga isso e ofereça criar manualmente regras (`.claude/stacks/<id>.md`), CI e permissões no mesmo padrão.

## 2. Esqueleto (com aprovação)
Leia `init` do perfil (`--list --json`). Mostre ao usuário o comando gerador sugerido para o framework do ADR (ex.: `go mod init`, `cargo init`, `uv init`, Spring Initializr, `npm init`), com os placeholders preenchidos, e execute **somente após aprovação**, dentro do subdiretório da stack. Pule se o projeto já tiver o manifesto (go.mod, Cargo.toml, pyproject.toml, package.json, pom.xml/build.gradle*).

## 3. Rode o bootstrap
Primeiro simule, depois aplique:
```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bootstrap_stack.py" --dir . --stack <spec> [--stack <spec> ...] --dry-run
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/bootstrap_stack.py" --dir . --stack <spec> [--stack <spec> ...] --install-lsp --json
```
Interprete o JSON: `created`/`updated`/`kept`, `missing_tools`, `lsp_installed`, `notes`.

O bootstrap também cria o gate de cobertura no CI (`--coverage-min`, padrão 80; pergunte se o time quer outro valor e registre no ADR) e `.devcontainer/devcontainer.json` com as toolchains das stacks, Docker (Testcontainers), kubectl/Helm, Terraform e Claude Code, nas mesmas versões do CI. Workflows saem com actions fixadas por SHA.

## 4. Ferramentas
Para cada item de `missing_tools`: obrigatórias → peça permissão e instale com o comando sugerido (prefira o gerenciador do sistema; nunca `curl | sh`); opcionais → liste em uma linha. Verifique a versão instalada.

## 5. Validação
Com os comandos de `.claude/stack.json` no caminho de cada stack: rode `build`, `test` e `lint`. Corrija o que for do esqueleto (config, imports, formatação). Se o `lint` reclamar de configuração gerada, ajuste a config e explique.

## 6. Fechamento
- `pre-commit autoupdate && pre-commit install` se `pre-commit` estiver disponível.
- Informe ao usuário: stacks ativas e comandos, arquivos criados, o que foi mantido, ferramentas pendentes, e que `/reload-plugins` ativa os plugins LSP na sessão atual.
- Sugira o commit (`chore: bootstrap <stacks> (ADR 0001)`) sem fazê-lo, salvo pedido explícito.
