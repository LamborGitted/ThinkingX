import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

// 独立开发模式仅公开演示数据目录。
export default defineConfig(({ mode }) => ({
  plugins: [vue()],
  publicDir: mode === 'fixture'
    ? fileURLToPath(new URL('../../contracts/examples', import.meta.url))
    : false,
  server: { proxy: { '/api': process.env.PRISM_API_ORIGIN || 'http://127.0.0.1:8000' } },
}))
