#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p docs/ops docs/product .claude services/conciliador
cat > .claude/stack.json <<'JSON'
{"version": 1, "adr": null, "stacks": [{"slug": "go-services-conciliador", "id": "go", "name": "Go", "path": "services/conciliador", "variant": "default",
 "commands": {"build": "go build ./...", "test": "go test ./...", "lint": "true", "format": "true", "audit": "true"}}]}
JSON
touch services/conciliador/Dockerfile
cat > docs/ops/slos.json <<'JSON'
{"version": 1, "services": [{"name": "go-services-conciliador", "owner": "@ana", "slos": [
  {"name": "disponibilidade", "type": "availability", "objective": 99.9},
  {"name": "latencia-webhook", "type": "latency", "objective": 99.0, "threshold_seconds": 0.25, "route": "/webhooks/adquirente"}]}]}
JSON
cat > docs/product/brief.md <<'MD'
# ConciliaPay — brief
Conciliação de pagamentos de adquirentes. Webhooks das adquirentes chegam em POST /webhooks/adquirente.
Requisitos: p99 do webhook abaixo de 250 ms; disponibilidade 99,9%. Volume: a definir com o comercial.
MD
