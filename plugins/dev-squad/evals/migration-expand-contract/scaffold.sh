#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p .claude services/conciliador/migrations services/conciliador/internal deploy/helm/go-services-conciliador
cat > .claude/stack.json <<'JSON'
{"version": 1, "adr": null, "stacks": [{"slug": "go-services-conciliador", "id": "go", "name": "Go", "path": "services/conciliador", "variant": "default",
 "commands": {"build": "go build ./...", "test": "go test ./...", "lint": "true", "format": "true", "audit": "true"}}]}
JSON
cat > services/conciliador/migrations/0001_pagamentos.up.sql <<'SQL'
CREATE TABLE pagamentos (id uuid PRIMARY KEY, valor bigint NOT NULL, criado_em timestamptz NOT NULL DEFAULT now());
SQL
cat > services/conciliador/internal/repo.go <<'GO'
package internal

const inserePagamento = `INSERT INTO pagamentos (id, valor) VALUES ($1, $2)`
const somaPagamentos = `SELECT coalesce(sum(valor), 0) FROM pagamentos`
GO
cat > deploy/helm/go-services-conciliador/values.yaml <<'YAML'
rollout:
  enabled: true
migrations:
  enabled: true
  command: ["/app", "migrate", "up"]
YAML
