import { defineConfig } from '@playwright/test'

// 真实后端模式：需要先手动启动
//   uv run --locked --env-file .env uvicorn apps.api.main:app --port 8000
//   npm --prefix apps/web run dev -- --host 127.0.0.1 --port 5173 --strictPort
export default defineConfig({
  testDir: './tests/acceptance-api',
  workers: 1,
  timeout: 60_000,
  use: {
    baseURL: process.env.PRISM_API_BASE ?? 'http://localhost:5173',
    trace: 'retain-on-failure',
    channel: process.env.PW_CHANNEL === 'chrome' ? 'chrome' : undefined
  }
})
