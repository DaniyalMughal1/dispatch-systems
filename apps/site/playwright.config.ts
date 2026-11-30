import { defineConfig } from "@playwright/test";

// End-to-end checks against a production build. Uses the installed Google Chrome; set
// E2E_BASE_URL to test an already-running server instead of starting one.
export default defineConfig({
  testDir: "tests/e2e",
  timeout: 90_000,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3100",
    channel: "chrome",
    viewport: { width: 1440, height: 900 },
    launchOptions: { args: ["--ignore-gpu-blocklist", "--use-angle=metal"] },
  },
  webServer: process.env.E2E_BASE_URL
    ? undefined
    : {
        command: "pnpm build && pnpm exec next start --port 3100",
        url: "http://localhost:3100",
        timeout: 240_000,
        reuseExistingServer: false,
        env: { NEXT_PUBLIC_DEMO_API_URL: "" },
      },
});
