import { defineConfig, devices } from "@playwright/test";

// Starts the API and web app, or reuses them locally if `make dev` is already running.
const reuseExistingServer = !process.env.CI;

export default defineConfig({
  testDir: "e2e",
  forbidOnly: !!process.env.CI,
  use: { ...devices["Desktop Chrome"], baseURL: "http://localhost:3000", trace: "retain-on-failure" },
  webServer: [
    {
      command: ".venv/bin/uvicorn app.main:create_app --factory --port 8000",
      cwd: "../..",
      url: "http://localhost:8000/api/v1/health/ready",
      reuseExistingServer,
    },
    {
      command: "node_modules/.bin/next dev --port 3000",
      url: "http://localhost:3000",
      env: { API_INTERNAL_URL: "http://localhost:8000" },
      reuseExistingServer,
    },
  ],
});
