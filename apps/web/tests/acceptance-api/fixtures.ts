import { test as base, expect } from '@playwright/test'
import { apiOrigin, startApi } from '../../scripts/live-server.mjs'

type LiveServer = { origin: string; restart: () => Promise<void> }
export const test = base.extend<{ live: LiveServer; missingSecret: boolean }>({
  missingSecret: [false, { option: true }],
  live: async ({ missingSecret }, use, info) => {
    const options = {
      database: info.outputPath('prism.sqlite3'),
      logPath: info.outputPath('api.log'),
      env: missingSecret ? { ZHIHU_ACCESS_SECRET: '' } : {},
    }
    let server = await startApi(options)
    try {
      await use({ origin: apiOrigin, restart: async () => { await server.stop(); server = await startApi(options) } })
    } finally { await server.stop() }
  },
})
export { expect }
