import { defineConfig, devices } from "@playwright/test";

/**
 * E2E against the real API and database (no mocks).
 * - Local: starts an isolated API (database *_e2e, reset on boot) and a production build of the
 *   web (`next build` + `next start`, in .next-e2e) proxying /api. E2E_WEB_MODE=dev uses `next dev`.
 * - Compose/CI: set E2E_BASE_URL to the Caddy URL of the test stack and nothing is started here.
 */
const external = process.env.E2E_BASE_URL;
const apiPort = process.env.E2E_API_PORT ?? "8001";
const webPort = process.env.E2E_WEB_PORT ?? "3100";
const baseURL = external ?? `http://127.0.0.1:${webPort}`;

export const E2E_EMAIL = process.env.E2E_EMAIL ?? "titular@example.com";
export const E2E_PASSWORD = process.env.E2E_PASSWORD ?? "SenhaE2eFicticia123";

const apiEnv = {
  APP_ENV: "test",
  DATABASE_URL: process.env.E2E_DATABASE_URL ?? "postgresql+psycopg://junin:junin_test_pw@127.0.0.1:55432/junin_e2e",
  REDIS_URL: process.env.E2E_REDIS_URL ?? "redis://127.0.0.1:56379/3",
  SESSION_SECRET: "e2e-session-secret-ficticio-0123456789abcdef",
  CSRF_SECRET: "e2e-csrf-secret-ficticio-0123456789abcdef",
  DATA_ENCRYPTION_KEY: "ZTJlLWNoYXZlLWZpY3RpY2lhLTMyLWJ5dGVzLW9rISE=",
  APP_BASE_URL: baseURL,
  ALLOWED_ORIGINS: baseURL,
  AI_MODE: "rules",
  WA_MODE: "import",
  MCP_ENABLED: "true",
  MEDIA_DIR: "../web/test-results/e2e-data/media",
  TOMBSTONE_FILE: "../web/test-results/e2e-data/tombstones.jsonl",
  BACKUP_DIR: "../web/test-results/e2e-data/backups",
  E2E_EMAIL,
  E2E_PASSWORD,
  E2E_API_PORT: apiPort,
};

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45_000,
  expect: { timeout: 10_000 },
  reporter: [["list"], ["html", { open: "never" }]],
  use: { baseURL, locale: "pt-BR", timezoneId: "America/Sao_Paulo", trace: "retain-on-failure", screenshot: "only-on-failure" },
  projects: [
    { name: "mobile", use: { ...devices["Pixel 7"], viewport: { width: 390, height: 844 } } },
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 800 } } },
  ],
  webServer: external
    ? undefined
    : [
        {
          command: "uv run --directory ../api python ../web/e2e/api_boot.py",
          url: `http://127.0.0.1:${apiPort}/health/ready`,
          env: apiEnv,
          timeout: 180_000,
          reuseExistingServer: false,
          stdout: "pipe",
        },
        {
          command:
            process.env.E2E_WEB_MODE === "dev"
              ? `npx next dev --port ${webPort} --hostname 127.0.0.1`
              : `npx next build && npx next start --port ${webPort} --hostname 127.0.0.1`,
          url: `http://127.0.0.1:${webPort}/login`,
          env: { JUNIN_DEV_API_ORIGIN: `http://127.0.0.1:${apiPort}`, NEXT_DIST_DIR: ".next-e2e", NEXT_TELEMETRY_DISABLED: "1" },
          timeout: 420_000,
          reuseExistingServer: false,
        },
      ],
});
