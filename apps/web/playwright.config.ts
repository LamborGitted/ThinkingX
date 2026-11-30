import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests',
  // A10 的验收用例需要 fixture 服务，由 playwright.acceptance.config.ts 单独运行。
  testIgnore: ['**/acceptance/**', '**/acceptance-api/**'],
  use: { baseURL: 'http://127.0.0.1:4178' },
  webServer: {
    command: 'npm run dev -- --host 127.0.0.1 --port 4178 --strictPort',
    url: 'http://127.0.0.1:4178',
  },
})
