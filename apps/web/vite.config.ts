import { fileURLToPath } from 'node:url'
import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const apiProxy = { '/api': process.env.PRISM_API_ORIGIN || 'http://127.0.0.1:8000' }

export default defineConfig(({ mode }) => ({
  plugins: [vue()],
  // 独立开发模式仅公开演示数据目录；其他模式直接请求后端 API。
  publicDir: mode === 'fixture'
    ? fileURLToPath(new URL('../../contracts/examples', import.meta.url))
    : false,
  server: { proxy: apiProxy },
  // `vite preview` 用于「直接运行」：同一端口代理 /api，避免跨域。
  preview: { proxy: apiProxy },
}))
