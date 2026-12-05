import { defineConfig, devices } from "@playwright/test";

// e2e runs against the production build served by `vite preview`.
// Research-data assertions skip automatically when public/generated is absent (e.g. CI on the public repo).
const exe = process.env.PW_CHROMIUM ?? (process.env.CI ? undefined : "/opt/pw-browsers/chromium");
const launchOptions = exe ? { executablePath: exe } : {};

export default defineConfig({
  testDir: "e2e",
  timeout: 30_000,
  use: { baseURL: "http://127.0.0.1:4173", trace: "off" },
  webServer: { command: "npx vite preview --port 4173 --strictPort", url: "http://127.0.0.1:4173", reuseExistingServer: true, timeout: 60_000 },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"], viewport: { width: 1360, height: 900 }, launchOptions } },
    { name: "mobile", use: { ...devices["Pixel 7"], launchOptions } },
  ],
});
