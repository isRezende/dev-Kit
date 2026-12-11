#!/usr/bin/env bash
# Valida a stack nextjs com as ferramentas reais, como um usuário faria: create-next-app (comando `init` do
# perfil, sem alteração) -> bootstrap -> lint/tipos -> Vitest com cobertura -> build standalone -> Playwright + axe
# (desktop e mobile) -> Lighthouse CI. Usado no job `nextjs-stack` do kit-ci.yml.
#   tests/nextjs/stack_e2e.sh <diretório vazio>
set -euo pipefail
KIT="$(cd "$(dirname "$0")/../.." && pwd)"
WORK="${1:?informe um diretório de trabalho}"
mkdir -p "$WORK/web"
cd "$WORK"
git init -q

init_cmd="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["init"][0]["command"])' \
  "$KIT/plugins/dev-squad/stacks/nextjs/profile.json")"
(cd web && bash -c "$init_cmd")
python3 "$KIT/plugins/dev-squad/scripts/bootstrap_stack.py" --dir . --stack nextjs@web --json > bootstrap.json

cd web
read_cmd() { python3 -c 'import json,sys; s=json.load(open(sys.argv[1])); print([x for x in s["stacks"] if x["slug"]=="nextjs-web"][0]["commands"][sys.argv[2]])' ../.claude/stack.json "$1"; }
bash -c "$(read_cmd lint)"
bash -c "$(read_cmd coverage)"
npm run build
cp -r public .next/standalone/ && cp -r .next/static .next/standalone/.next/
npx playwright install --with-deps chromium
bash -c "$(read_cmd e2e)"
bash -c "$(read_cmd lighthouse)"
echo "stack nextjs: ok"
