// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
// Acessibilidade automatizada (axe, WCAG 2.x A/AA) em cada página listada. Automação pega parte dos problemas:
// os critérios de docs/ux/a11y.md que exigem julgamento (ordem de foco, textos, leitores de tela) seguem manuais.
import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

/** Páginas a auditar (inclua as telas de docs/ux/screens.md). Cite o requisito no título do teste (ex.: RNF-010). */
const PAGES = ["/"];
const WCAG_TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

for (const path of PAGES) {
  test(`sem violações de acessibilidade WCAG A/AA em ${path}`, async ({ page }) => {
    await page.goto(path);
    const results = await new AxeBuilder({ page }).withTags(WCAG_TAGS).analyze();
    expect(results.violations.map((v) => `${v.id}: ${v.help} (${v.nodes.length})`)).toEqual([]);
  });
}

test("navegação por teclado chega a um elemento focável com foco visível", async ({ page }) => {
  await page.goto("/");
  await page.keyboard.press("Tab");
  const focused = page.locator(":focus");
  await expect(focused).toHaveCount(1);
  const outline = await focused.evaluate((el) => {
    const s = getComputedStyle(el);
    return `${s.outlineStyle} ${s.outlineWidth} ${s.boxShadow}`;
  });
  expect(outline).not.toMatch(/^none 0px none$/);
});
