#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p docs/adr
cat > docs/adr/0001-escolha-de-stack.md <<'MD'
# 0001. Usar Go no serviço de conciliação
- Status: aceito
## Decisão
Escolhida: Go 1.x + PostgreSQL.
## Bootstrap
`--stack go@services/conciliador`
MD
