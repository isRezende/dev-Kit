#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p docs/plan
cat > docs/plan/backlog.json <<'JSON'
{"version": 1, "milestones": [{"key": "M1", "title": "Walking skeleton", "epics": [{"key": "E1", "title": "Ingestão",
 "tasks": [{"key": "T1", "title": "Esqueleto da API", "acceptance": ["Dado GET /health, então 200"], "role": "sre-platform", "size": "P", "depends_on": []},
           {"key": "T2", "title": "Webhook com HMAC", "acceptance": ["Dado assinatura inválida, então 401"], "role": "senior-engineer", "size": "M", "depends_on": ["T1"]}]}]}]}
JSON
