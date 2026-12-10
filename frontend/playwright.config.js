import { defineConfig } from '@playwright/test'
import { fileURLToPath } from 'node:url'

const projectRoot = fileURLToPath(new URL('../', import.meta.url))
const windows = process.platform === 'win32'
const python = windows ? '.\\.venv\\Scripts\\python.exe' : './.venv/bin/python'
const frontendPort = 55173
const apiPort = 58108
const frontend = `http://127.0.0.1:${frontendPort}`
const backend = `http://127.0.0.1:${apiPort}`
const releasePort = 58109
const release = `http://127.0.0.1:${releasePort}`

export default defineConfig({
  testDir: './tests/e2e',
  workers: 1,
  timeout: 45_000,
  expect: { timeout: 15_000 },
  projects: [
    { name: 'development', testIgnore: '**/release.spec.js', use: { baseURL: frontend } },
    { name: 'release', testMatch: '**/release.spec.js', use: { baseURL: release } },
  ],
  reporter: [['list'], ['html', { open: 'never' }]],
  use: {
    channel: process.env.PLAYWRIGHT_CHANNEL || undefined,
    viewport: { width: 1440, height: 900 },
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  webServer: [
    {
      command: `"${python}" -m backend.tests.e2e_server`,
      cwd: projectRoot,
      url: `${backend}/api/health`,
      env: {
        QUERY_PILOT_AI: 'mock',
        QUERY_PILOT_TEST_ORIGIN: frontend,
        QUERY_PILOT_TEST_API_PORT: String(apiPort),
      },
      reuseExistingServer: false,
    },
    {
      command: `node node_modules/vite/bin/vite.js --port ${frontendPort}`,
      url: frontend,
      env: { VITE_API_BASE_URL: `${backend}/api` },
      reuseExistingServer: false,
    },
    {
      command: `"${python}" -m backend.tests.e2e_server`,
      cwd: projectRoot,
      url: `${release}/api/health`,
      env: {
        QUERY_PILOT_AI: 'mock',
        QUERY_PILOT_TEST_ENGINE: 'mock',
        QUERY_PILOT_TEST_PUBLIC_DEMO: '1',
        QUERY_PILOT_TEST_ORIGIN: release,
        QUERY_PILOT_TEST_API_PORT: String(releasePort),
      },
      reuseExistingServer: false,
    },
  ],
})
