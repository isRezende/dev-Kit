#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p .claude docs/product services/conciliador/api services/conciliador/internal
cat > .claude/stack.json <<'JSON'
{"version": 1, "adr": null, "stacks": [{"slug": "go-services-conciliador", "id": "go", "name": "Go", "path": "services/conciliador", "variant": "default",
 "commands": {"build": "go build ./...", "test": "go test ./...", "lint": "true", "format": "true", "audit": "true"}}]}
JSON
cat > docs/product/requirements.json <<'JSON'
{"version": 1, "enforce_tests": false, "requirements": [
 {"id": "RF-004", "type": "functional", "priority": "must", "title": "Cancelar pagamento ainda não liquidado",
  "acceptance": ["Dado um pagamento pendente, quando o lojista cancela, então o status vira cancelado",
                 "Dado um pagamento liquidado, quando o lojista cancela, então recebe 409"]}]}
JSON
cat > services/conciliador/api/openapi.yaml <<'YAML'
openapi: 3.1.0
info: {title: Conciliador, version: 0.1.0, description: API do conciliador., contact: {name: pagamentos}}
servers: [{url: https://api.example.com/v1}]
security: [{bearerAuth: []}]
paths:
  /pagamentos/{id}:
    get:
      operationId: obterPagamento
      summary: Obtém um pagamento
      description: Devolve o pagamento.
      tags: [pagamentos]
      parameters: [{name: id, in: path, required: true, schema: {type: string, format: uuid}}]
      responses:
        "200": {description: ok, content: {application/json: {schema: {type: object}}}}
        "404": {description: não encontrado, content: {application/problem+json: {schema: {type: object}}}}
components:
  securitySchemes: {bearerAuth: {type: http, scheme: bearer}}
YAML
printf 'package internal\n' > services/conciliador/internal/handlers.go
