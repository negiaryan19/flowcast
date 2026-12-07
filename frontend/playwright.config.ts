import { existsSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { defineConfig, devices } from "@playwright/test";

const useSystemChrome =
  !process.env.CI &&
  process.platform === "darwin" &&
  existsSync("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome");

const pythonCmd =
  process.env.FLOWCAST_TEST_PYTHON ??
  (existsSync("/Users/aryannegi/.venvs/flowcast/bin/python")
    ? "/Users/aryannegi/.venvs/flowcast/bin/python"
    : "python3");
const apiUrl = "http://127.0.0.1:8765";
const appUrl = "http://127.0.0.1:4175";

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: {
    baseURL: appUrl,
    trace: "on-first-retry",
  },
  projects: [
    {
      name: useSystemChrome ? "chrome" : "chromium",
      use: {
        ...devices["Desktop Chrome"],
        ...(useSystemChrome ? { channel: "chrome" } : {}),
      },
    },
    ...(process.env.FLOWCAST_CROSS_BROWSER === "true"
      ? [
          {
            name: "firefox",
            use: {
              ...devices["Desktop Firefox"],
              launchOptions: {
                firefoxUserPrefs: {
                  "webgl.force-enabled": true,
                  "webgl.disabled": false,
                  "webgl.enable-webgl2": true,
                  "gfx.webrender.software": true,
                  "gfx.webrender.software.opengl": true,
                },
              },
            },
          },
          { name: "webkit", use: { ...devices["Desktop Safari"] } },
        ]
      : []),
  ],
  webServer: [
    {
      command: `${pythonCmd} -m uvicorn api.main:app --host 127.0.0.1 --port 8765`,
      cwd: "..",
      url: `${apiUrl}/health/ready`,
      reuseExistingServer: false,
      env: {
        ...process.env,
        FLOWCAST_DISABLE_DOTENV: "true",
        FLOWCAST_AUTH_DB: join(
          tmpdir(),
          `flowcast-e2e-${process.pid}-${Date.now()}.sqlite3`,
        ),
        FLOWCAST_LOG_SCENARIOS: "true",
        DATABASE_URL: "",
        GEMINI_API_KEY: "",
        FLOWCAST_ALLOW_ORIGINS: appUrl,
        FLOWCAST_COOKIE_SECURE: "false",
        FLOWCAST_COOKIE_SAMESITE: "strict",
        FLOWCAST_AUTH_RATE_LIMIT: "100",
      },
    },
    {
      command:
        "npm run build && npx vite preview --host 127.0.0.1 --port 4175 --strictPort",
      url: appUrl,
      timeout: 120_000,
      reuseExistingServer: false,
      env: { ...process.env, VITE_API_URL: apiUrl },
    },
  ],
});
