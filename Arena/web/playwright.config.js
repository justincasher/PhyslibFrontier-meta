import { defineConfig, devices } from "@playwright/test";

const url = "http://127.0.0.1:4176";

export default defineConfig({
  testDir: "./e2e",
  outputDir: ".test-artifacts",
  fullyParallel: true,
  use: { baseURL: url },
  projects: [{ name: "chromium", use: devices["Desktop Chrome"] }],
  webServer: { command: "pnpm build && pnpm preview --host 127.0.0.1 --port 4176 --strictPort", url },
});
