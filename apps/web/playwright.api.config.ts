import { defineConfig } from '@playwright/test'
import { apiOrigin, webOrigin, webPort } from './scripts/live-server.mjs'

if (process.env.PRISM_LIVE !== '1') {
  throw new Error('真实验收会调用知乎和模型并产生费用。请显式设置 PRISM_LIVE=1；未开启不算通过或跳过。')
}

export default defineConfig({
  testDir: './tests/acceptance-api',
  workers: 1,
  retries: 0,
  timeout: 240_000,
  expect: { timeout: 5000 },
  reporter: [['list'], ['json', { outputFile: 'test-results/live-report.json' }]],
  use: {
    baseURL: webOrigin,
    channel: process.env.PW_CHANNEL === 'chrome' ? 'chrome' : undefined,
    actionTimeout: 10_000,
    navigationTimeout: 15_000,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: {
    command: `node node_modules/vite/bin/vite.js --host 127.0.0.1 --port ${webPort} --strictPort`,
    env: { PRISM_API_ORIGIN: apiOrigin },
    url: webOrigin,
    reuseExistingServer: false,
    timeout: 30_000,
  },
})
