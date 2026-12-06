import { spawn } from 'node:child_process'
import { createWriteStream, existsSync, mkdirSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

export const root = fileURLToPath(new URL('../../../', import.meta.url))
const webRoot = resolve(root, 'apps/web')

function port(name, fallback) {
  const value = Number(process.env[name] ?? fallback)
  if (!Number.isInteger(value) || value < 1024 || value > 65535) throw new Error(`${name} 必须是 1024–65535 的端口`)
  return value
}
export const apiPort = port('PRISM_API_PORT', 18000)
export const webPort = port('PRISM_WEB_PORT', 15173)
export const apiOrigin = `http://127.0.0.1:${apiPort}`
export const webOrigin = `http://127.0.0.1:${webPort}`

async function launch(command, args, options, ready, logPath) {
  mkdirSync(dirname(logPath), { recursive: true })
  const log = createWriteStream(logPath, { flags: 'a' })
  const child = spawn(command, args, {
    ...options, stdio: ['ignore', 'pipe', 'pipe'], detached: process.platform !== 'win32',
  })
  const { promise: exited, resolve: resolveExit } = Promise.withResolvers()
  child.once('close', (code, signal) => { log.end(); resolveExit({ code, signal }) })
  let stopping
  const stop = () => stopping ??= (async () => {
    if (child.exitCode !== null || child.signalCode !== null || !child.pid) return
    if (process.platform === 'win32') {
      const killer = spawn('taskkill', ['/pid', String(child.pid), '/T', '/F'], { stdio: 'ignore' })
      const { promise, resolve, reject } = Promise.withResolvers()
      killer.once('error', reject)
      killer.once('close', resolve)
      await promise
    } else {
      const signal = value => {
        try { process.kill(-child.pid, value) } catch (error) { if (error.code !== 'ESRCH') throw error }
      }
      signal('SIGTERM')
      const timer = setTimeout(() => signal('SIGKILL'), 10_000)
      try { await exited } finally { clearTimeout(timer) }
    }
    await exited
  })()
  try {
    const { promise, resolve: resolveReady, reject } = Promise.withResolvers()
    const timer = setTimeout(() => reject(new Error(`服务启动超时；见 ${logPath}`)), 20_000)
    let tail = ''
    const onData = chunk => {
      log.write(chunk)
      tail = (tail + chunk.toString()).slice(-2048)
      if (ready.test(tail)) { clearTimeout(timer); resolveReady() }
    }
    child.stdout.on('data', onData)
    child.stderr.on('data', onData)
    child.once('error', error => { clearTimeout(timer); reject(error) })
    child.once('close', () => { clearTimeout(timer); reject(new Error(`服务提前退出；见 ${logPath}`)) })
    await promise
  } catch (error) {
    await stop()
    throw error
  }
  return { stop, exited }
}

export async function startApi({ database, logPath, env = {} }) {
  mkdirSync(dirname(database), { recursive: true })
  const dotenv = resolve(root, '.env')
  // uv's Windows argument parsing drops backslashes in --env-file paths.
  const dotenvArgument = dotenv.replaceAll('\\', '/')
  const server = await launch('uv', [
    'run', '--locked', ...(existsSync(dotenv) ? ['--env-file', dotenvArgument] : []),
    'uvicorn', 'apps.api.main:app', '--host', '127.0.0.1', '--port', String(apiPort),
  ], { cwd: root, env: { ...process.env, ...env, PRISM_DB_PATH: database } }, /Uvicorn running on/, logPath)
  try {
    const response = await fetch(`${apiOrigin}/healthz`, { signal: AbortSignal.timeout(5000) })
    if (!response.ok || (await response.json()).status !== 'ok') throw new Error('后端健康检查失败')
  } catch (error) {
    await server.stop()
    throw error
  }
  return server
}

export async function startWeb(logPath) {
  return launch(process.execPath, [
    resolve(webRoot, 'node_modules/vite/bin/vite.js'), '--host', '127.0.0.1', '--port', String(webPort), '--strictPort',
  ], { cwd: webRoot, env: { ...process.env, PRISM_API_ORIGIN: apiOrigin } }, /Local:\s+http:/, logPath)
}
