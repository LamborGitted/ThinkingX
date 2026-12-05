import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  // A10 的验收用例需要 fixture 服务，由 playwright.acceptance.config.ts 单独运行。
  testIgnore: ['**/acceptance/**', '**/acceptance-api/**'],
  // Locally we can point at the installed Chrome (PW_CHANNEL=chrome); CI keeps the bundled browser.
  use: { baseURL: 'http://127.0.0.1:4178', channel: process.env.PW_CHANNEL === 'chrome' ? 'chrome' : undefined },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 4178 --strictPort',
    url: 'http://127.0.0.1:4178',
  },
})
