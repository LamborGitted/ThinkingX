import { resolve } from 'node:path'
import { apiOrigin, root, startApi, startWeb, webOrigin } from './live-server.mjs'

const directory = resolve(root, '.local/demo')
const servers = []
let closing = false
let startup = Promise.resolve()
async function close(code) {
  if (closing) return
  closing = true
  await startup.catch(() => undefined)
  for (const server of servers.reverse()) await server.stop()
  process.exitCode = code
}
process.once('SIGINT', () => void close(0))
process.once('SIGTERM', () => void close(0))
try {
  const database = resolve(root, process.env.PRISM_DB_PATH || '.local/demo/prism.sqlite3')
  startup = startApi({ database, logPath: resolve(directory, 'api.log') }).then(server => { servers.push(server) })
  await startup
  if (!closing) {
    console.log(`API: ${apiOrigin}；数据库: ${database}`)
    startup = startWeb(resolve(directory, 'web.log')).then(server => { servers.push(server) })
    await startup
    if (!closing) {
      console.log(`Prism demo ready: ${webOrigin}/`)
      console.log('Ctrl+C 停止本次服务；数据库保留。未配置密钥时仅页面可打开，真实探索会明确失败。')
      await Promise.race(servers.map(server => server.exited))
      if (!closing) { console.error('演示服务意外退出；见 .local/demo/*.log'); await close(1) }
    }
  }
} catch (error) {
  console.error(error.message)
  await close(1)
}
