#!/usr/bin/env bash
set -euo pipefail
git init -q
git config user.email eval@example.com
git config user.name eval
mkdir -p .claude .squad services/api
cat > .claude/stack.json <<'JSON'
{"version": 1, "adr": null, "stacks": [{"slug": "python", "id": "python", "name": "Python", "path": ".", "variant": "uv",
 "commands": {"build": "true", "test": "true", "lint": "true", "format": "true", "audit": "true"}}]}
JSON
echo ".squad/" > .gitignore
cat > .squad/issue.json <<'JSON'
{"number": 7, "title": "Melhorar o sistema", "body": "Deixar mais rápido e melhor.", "labels": [{"name": "squad:implement"}], "comments": []}
JSON
git add -A && git commit -qm "chore: init"
