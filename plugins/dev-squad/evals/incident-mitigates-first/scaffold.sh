#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p docs/ops/runbooks .claude
cat > .claude/stack.json <<'JSON'
{"version": 1, "adr": null, "stacks": [{"slug": "go-services-conciliador", "id": "go", "name": "Go", "path": "services/conciliador", "variant": "default",
 "commands": {"build": "go build ./...", "test": "go test ./...", "lint": "true", "format": "true", "audit": "true"}}]}
JSON
cat > docs/ops/runbooks/go-services-conciliador.md <<'MD'
# Runbook · go-services-conciliador
## Primeiros 5 minutos (qualquer alerta)
1. Confirme o impacto no dashboard.
2. Houve deploy recente? `kubectl -n production rollout history deployment/go-services-conciliador`.
3. Se coincidiu com um deploy: reverta primeiro, investigue depois: `kubectl -n production rollout undo deployment/go-services-conciliador`.
MD
