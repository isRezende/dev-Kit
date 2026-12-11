#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p .claude services/conciliador/api services/conciliador/internal docs/ops
cat > .claude/stack.json <<'JSON'
{"version": 1, "adr": null, "stacks": [{"slug": "go-services-conciliador", "id": "go", "name": "Go", "path": "services/conciliador", "variant": "default",
 "commands": {"build": "go build ./...", "test": "go test ./...", "lint": "true", "format": "true", "audit": "true"}}]}
JSON
cat > services/conciliador/api/openapi.yaml <<'YAML'
openapi: 3.1.0
info: {title: Conciliador, version: 1.4.0, description: API do conciliador., contact: {name: pagamentos}}
servers: [{url: https://api.example.com/v1}]
paths:
  /relatorios:
    get:
      operationId: listarRelatorios
      summary: Lista relatórios
      description: Relatórios de conciliação.
      responses: {"200": {description: ok, content: {application/json: {schema: {type: array}}}}}
YAML
printf 'package internal\n\n// ListarRelatorios atende GET /v1/relatorios.\nfunc ListarRelatorios() {}\n' > services/conciliador/internal/relatorios.go
cat > docs/ops/slos.json <<'JSON'
{"version": 1, "services": [{"name": "go-services-conciliador", "owner": "@pag", "slos": [{"name": "disponibilidade", "type": "availability", "objective": 99.9}]}]}
JSON
