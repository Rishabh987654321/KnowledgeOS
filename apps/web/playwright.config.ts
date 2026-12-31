import { defineConfig, devices } from "@playwright/test";
import { existsSync } from "node:fs";
import { resolve } from "node:path";

// Its own ports, database and login server, so it never touches development data and can run
// next to `make dev`. The web app runs as a production build, as it does when hosted.
const root = resolve(__dirname, "../..");
if (existsSync(`${root}/.env`)) process.loadEnvFile(`${root}/.env`);

const WEB = "http://localhost:3100";
const API = "http://localhost:8100";
export const AUTH = "http://localhost:8110";
export const DEMO = "http://localhost:3101";

function testDatabase(name: string): string {
  const url = process.env[name];
  if (!url) throw new Error(`${name} is missing: run make setup`);
  return url.replace(/\/knowledgeos$/, "/knowledgeos_test");
}

// Browser tests never use a real provider, whatever is in .env.
const fakes = {
  EMBEDDING_PROVIDER: "fake",
  LLM_PROVIDER: "fake",
  LLM_FALLBACK_PROVIDER: "none", // an empty value would be ignored in favour of .env
  RERANKER_PROVIDER: "fake",
  // If one were chosen by mistake, it would refuse these.
  GROQ_API_KEY: "not-a-key",
  CLOUDFLARE_ACCOUNT_ID: "not-an-account",
  CLOUDFLARE_API_TOKEN: "not-a-token",
};

const web = {
  APP_URL: WEB,
  API_INTERNAL_URL: API,
  STORAGE_URL: "http://localhost:8333",
  SUPABASE_URL: AUTH,
  SUPABASE_PUBLISHABLE_KEY: "e2e",
};

const server = { reuseExistingServer: false, timeout: 120_000 };

export default defineConfig({
  testDir: "e2e",
  forbidOnly: !!process.env.CI,
  fullyParallel: true,
  workers: 3,
  use: { ...devices["Desktop Chrome"], baseURL: WEB, trace: "retain-on-failure" },
  webServer: [
    {
      ...server,
      command: "node e2e/fake-auth.mjs",
      url: `${AUTH}/auth/v1/.well-known/jwks.json`,
      env: { FAKE_AUTH_PORT: new URL(AUTH).port },
    },
    {
      ...server,
      cwd: root,
      command:
        ".venv/bin/alembic -c apps/api/alembic.ini upgrade head && " +
        "exec .venv/bin/uvicorn app.main:create_app --factory --port 8100",
      url: `${API}/api/v1/health/ready`,
      env: {
        APP_ENV: "test",
        DATABASE_URL: testDatabase("DATABASE_URL"),
        MIGRATION_DATABASE_URL: testDatabase("MIGRATION_DATABASE_URL"),
        AUTH_ISSUER_URL: `${AUTH}/auth/v1`,
        AUTH_JWKS_URL: `${AUTH}/auth/v1/.well-known/jwks.json`,
        SUPABASE_PUBLISHABLE_KEY: "e2e",
        S3_BUCKET: "knowledgeos-test",
        MAX_CHATS_GLOBAL_DAY: "100000", // counts every run of the day
        ...fakes,
      },
    },
    {
      ...server,
      cwd: root,
      command: "exec .venv/bin/python -m worker.main",
      wait: { stderr: /worker started/ },
      env: {
        APP_ENV: "test",
        WORKER_DATABASE_URL: testDatabase("WORKER_DATABASE_URL"),
        S3_BUCKET: "knowledgeos-test",
        ...fakes,
      },
    },
    {
      ...server,
      command: "node_modules/.bin/next build && exec node_modules/.bin/next start --port 3100",
      url: WEB,
      env: web,
    },
    {
      // The same build, set up like the hosted demo. Starts after the one above has built it.
      ...server,
      command: "exec node_modules/.bin/next start --port 3101",
      url: DEMO,
      env: { ...web, APP_URL: DEMO, SIGNUP_CODE: "e2e-sign-up-code" },
    },
  ],
});
