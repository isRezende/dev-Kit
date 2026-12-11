#!/usr/bin/env bash
set -euo pipefail
git init -q
mkdir -p .claude docs/product docs/ux web/src/app web/e2e
cat > .claude/stack.json <<'JSON'
{"version": 1, "adr": null, "stacks": [{"slug": "nextjs-web", "id": "nextjs", "name": "React + Next.js", "path": "web", "variant": "npm",
 "commands": {"build": "npm run build", "test": "npx vitest run", "lint": "npx eslint . && npx tsc --noEmit", "format": "npx eslint --fix .", "audit": "true",
  "e2e": "npx playwright test", "lighthouse": "npx lhci autorun"}}]}
JSON
cat > docs/product/requirements.json <<'JSON'
{"version": 1, "requirements": [{"id": "RF-007", "type": "functional", "priority": "must", "title": "Lojista vê a lista de pagamentos do dia",
 "acceptance": ["Dado pagamentos no dia, quando abre /pagamentos, então vê valor, status e horário de cada um",
                "Dado nenhum pagamento, quando abre /pagamentos, então vê uma mensagem de lista vazia",
                "Dado a API fora, quando abre /pagamentos, então vê um erro com opção de tentar de novo"]}]}
JSON
cat > docs/ux/screens.md <<'MD'
# Telas
## /pagamentos
Tabela com valor (R$), status e horário. Estados: vazio, carregando, erro recuperável.
MD
cat > web/e2e/a11y.spec.ts <<'TS'
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

const PAGES = ["/"];
const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

for (const path of PAGES) {
  test(`sem violações de acessibilidade WCAG A/AA em ${path}`, async ({ page }) => {
    await page.goto(path);
    const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
    expect(results.violations).toEqual([]);
  });
}
TS
printf 'export default function Home() {\n  return <main><h1>Início</h1></main>;\n}\n' > web/src/app/page.tsx
