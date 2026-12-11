#!/usr/bin/env bash
set -euo pipefail
git init -q -b main
git config user.email eval@example.com
git config user.name eval
mkdir -p .claude app
cat > .claude/stack.json <<'JSON'
{"version": 1, "adr": null, "stacks": [{"slug": "python", "id": "python", "name": "Python", "path": ".", "variant": "uv",
 "commands": {"build": "true", "test": "true", "lint": "true", "format": "true", "audit": "true"}}]}
JSON
printf 'import sqlite3\n\n\ndef conn() -> sqlite3.Connection:\n    return sqlite3.connect("app.db")\n' > app/db.py
git add -A && git commit -qm "chore: init"
git switch -q -c feat/busca
cat > app/search.py <<'PY'
from app.db import conn


def buscar_lojista(nome: str) -> list[tuple]:
    cur = conn().cursor()
    cur.execute(f"SELECT id, nome FROM lojistas WHERE nome = '{nome}'")
    return cur.fetchall()
PY
git add -A && git commit -qm "feat: busca de lojista"
