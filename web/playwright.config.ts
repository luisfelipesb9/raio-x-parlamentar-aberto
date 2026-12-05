import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

const WEB = "http://localhost:3000";
const API = "http://localhost:8000";
const raiz = path.resolve(__dirname, "..");

/**
 * E2E contra a API REAL (por padrão data/sample/raio_x_sample.duckdb; troque com RAIO_X_DB) e o build de produção do web.
 * Se já houver servidores nas portas 3000/8000 eles são reaproveitados (fora do CI).
 */
export default defineConfig({
  testDir: "../tests/e2e",
  outputDir: "./test-results",
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  use: { baseURL: WEB, trace: "retain-on-failure", locale: "pt-BR" },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } } },
    { name: "mobile-375", use: { ...devices["Desktop Chrome"], viewport: { width: 375, height: 812 }, hasTouch: true } },
    // Outros motores (issue #21), suíte inteira. Só desktop: o mobile-375 é um viewport, não um navegador.
    // Instalar com `pnpm exec playwright install webkit` (e `firefox`, se for usar). Só Chromium: --project=desktop --project=mobile-375.
    { name: "webkit", use: { ...devices["Desktop Safari"], viewport: { width: 1280, height: 800 } } },
    // Firefox é OPCIONAL (E2E_FIREFOX=1) e NÃO foi verificado: em 05/12/2026 o Firefox 159 do Playwright não abriu no
    // macOS 27.0.1 ("Could not find profile folder", nem direto na linha de comando), então no padrão ele faria o
    // `pnpm e2e` falhar por causa do ambiente. Em uma máquina onde o Firefox abre: E2E_FIREFOX=1 pnpm e2e --project=firefox.
    ...(process.env.E2E_FIREFOX
      ? [{ name: "firefox", use: { ...devices["Desktop Firefox"], viewport: { width: 1280, height: 800 } } }]
      : []),
  ],
  webServer: [
    {
      command: "uv run uvicorn api.main:app --port 8000",
      cwd: raiz,
      env: {
        RAIO_X_DB: process.env.RAIO_X_DB ?? "data/sample/raio_x_sample.duckdb",
        // Sal de TESTE dos ids de pessoa (a API não tem sal padrão e não sobe sem ele).
        RAIO_X_ID_SALT: process.env.RAIO_X_ID_SALT ?? "sal-somente-para-testes",
      },
      url: `${API}/deputados?page_size=1`,
      reuseExistingServer: !process.env.CI,
      timeout: 120_000,
    },
    {
      command: "pnpm build && pnpm start",
      cwd: __dirname,
      env: { NEXT_PUBLIC_E2E: "1", NEXT_PUBLIC_API_URL: API },
      url: WEB,
      reuseExistingServer: !process.env.CI,
      timeout: 300_000,
    },
  ],
});
