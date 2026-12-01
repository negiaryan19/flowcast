import { existsSync } from "node:fs";
import { defineConfig, devices } from "@playwright/test";

const useSystemChrome =
  !process.env.CI &&
  process.platform === "darwin" &&
  existsSync("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome");

const pythonCmd = existsSync("/Users/aryannegi/.venvs/flowcast/bin/python")
  ? "/Users/aryannegi/.venvs/flowcast/bin/python"
  : "python3";

export default defineConfig({
  testDir: "./e2e",
  timeout: 45_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: "list",
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "on-first-retry",
    ...(useSystemChrome ? { channel: "chrome" } : {}),
  },
  projects: [
    {
      name: useSystemChrome ? "chrome" : "chromium",
      use: {
        ...devices["Desktop Chrome"],
        ...(useSystemChrome ? { channel: "chrome" } : {}),
      },
    },
  ],
  webServer: [
    {
      command: `rm -f /tmp/flowcast-e2e-auth.sqlite3 && ${pythonCmd} -m uvicorn api.main:app --host 127.0.0.1 --port 8000`,
      cwd: "..",
      url: "http://127.0.0.1:8000/health",
      reuseExistingServer: !process.env.CI,
      env: {
        ...process.env,
        FLOWCAST_DISABLE_DOTENV: "true",
        FLOWCAST_AUTH_DB: "/tmp/flowcast-e2e-auth.sqlite3",
        FLOWCAST_LOG_SCENARIOS: "true",
        DATABASE_URL: "",
        GEMINI_API_KEY: "",
      },
    },
    {
      command:
        "npm run build && npx vite preview --host 127.0.0.1 --port 5173 --strictPort",
      url: "http://127.0.0.1:5173",
      timeout: 120_000,
      reuseExistingServer: !process.env.CI,
    },
  ],
});
