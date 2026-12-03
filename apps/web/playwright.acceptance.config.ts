import { defineConfig } from '@playwright/test'

// A10 验收：固定用 fixture 模式起独立的 dev server，不依赖后端与密钥。
export default defineConfig({
  testDir: './tests/acceptance',
  timeout: 90_000,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: 'http://127.0.0.1:4179',
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
    channel: process.env.PW_CHANNEL === 'chrome' ? 'chrome' : undefined,
  },
  webServer: {
    command: 'npm run dev:fixture -- --host 127.0.0.1 --port 4179 --strictPort',
    url: 'http://127.0.0.1:4179',
    reuseExistingServer: false,
  },
})
