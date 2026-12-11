// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
import { defineConfig, devices } from "@playwright/test";

const port = Number(process.env.E2E_PORT ?? 3100);
const baseURL = process.env.E2E_BASE_URL ?? `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: { baseURL, trace: "retain-on-failure", locale: "pt-BR" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], channel: process.env.E2E_CHANNEL } },
    { name: "mobile", use: { ...devices["Pixel 7"], channel: process.env.E2E_CHANNEL } },
  ],
  // Sem E2E_BASE_URL, sobe o build de produção (standalone) — o mesmo artefato da imagem.
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: `node .next/standalone/server.js`,
        env: { PORT: String(port), HOSTNAME: "127.0.0.1" },
        url: `${baseURL}/livez`,
        reuseExistingServer: !process.env.CI,
        timeout: 60_000,
      },
});
