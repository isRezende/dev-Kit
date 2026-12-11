// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
import { expect, test } from "@playwright/test";

test("health e headers de segurança", async ({ request }) => {
  const live = await request.get("/livez");
  expect(live.status()).toBe(200);
  const home = await request.get("/");
  expect(home.status()).toBe(200);
  const headers = home.headers();
  expect(headers["x-powered-by"]).toBeUndefined();
  expect(headers["x-content-type-options"]).toBe("nosniff");
  expect(headers["referrer-policy"]).toBe("strict-origin-when-cross-origin");
});

test("página inicial renderiza com título e idioma", async ({ page }) => {
  await page.goto("/");
  await expect(page).toHaveTitle(/.+/);
  await expect(page.locator("html")).toHaveAttribute("lang", /^pt/);
});
