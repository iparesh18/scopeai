import { defineConfig } from "@playwright/test";

// Playwright end-to-end tests.
//   npm run test:e2e   -> UI tests with a mocked API (free, fast, no backend needed)
//   npm run test:live  -> one full run against the REAL backend (needs uvicorn running; uses Groq quota)
// E2E_PORT lets a run use its own Vite server, e.g. pointed at another backend:
//   VITE_API_URL=http://127.0.0.1:8001 E2E_PORT=5174 npm run test:live
const PORT = process.env.E2E_PORT || "5173";

export default defineConfig({
  testDir: "./e2e",
  timeout: 30_000,
  fullyParallel: true,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: `http://localhost:${PORT}`,
    channel: "chrome", // Use the Chrome already installed on this machine (no browser download)
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: `npm run dev -- --port ${PORT} --strictPort`,
    url: `http://localhost:${PORT}`,
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
