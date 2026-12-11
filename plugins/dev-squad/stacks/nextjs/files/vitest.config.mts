// managed-by: dev-squad (bootstrap-stack). Remova esta linha para assumir o arquivo.
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  test: {
    environment: "jsdom",
    include: ["src/**/*.test.{ts,tsx}"],
    coverage: {
      provider: "v8",
      include: ["src/**/*.{ts,tsx}"],
      // Páginas, layouts e o bootstrap do OTel são cobertos pelos testes E2E (Playwright), não por unidade.
      exclude: [
        "src/**/*.test.{ts,tsx}",
        "src/app/**/{page,layout,loading,error,not-found,global-error,template,default}.tsx",
        "src/instrumentation*.ts",
      ],
    },
  },
});
