import { spawn } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test as base, type APIRequestContext, type Page } from '@playwright/test'
import type { components } from '../src/api.generated'

type Exploration = components['schemas']['Exploration']
type StartRequest = components['schemas']['StartProactiveResearch']

const test = base.extend<object, { backend: string }>({
  backend: [async ({}, use, workerInfo) => {
    const repository = fileURLToPath(new URL('../../../', import.meta.url))
    const server = spawn('uv', ['run', '--locked', 'python', '-m', 'apps.web.tests.support.b09_server'], {
      cwd: repository,
      env: {
        ...process.env,
        PYTHONDONTWRITEBYTECODE: '1',
        PRISM_DB_PATH: join(workerInfo.project.outputDir, `b09-${workerInfo.workerIndex}.sqlite3`),
      },
      stdio: ['ignore', 'pipe', 'pipe'],
      windowsHide: true,
    })
    const closed = new Promise<void>(resolve => {
      server.once('exit', () => resolve())
      server.once('error', () => resolve())
    })
    let address: string | undefined
    try {
      address = await new Promise<string>((resolve, reject) => {
        let log = ''
        let output = ''
        const timeout = setTimeout(() => reject(new Error(`B09 API 启动超时。\n${log}`)), 15_000)
        server.stderr.setEncoding('utf8').on('data', chunk => { log += chunk })
        server.stdout.setEncoding('utf8').on('data', chunk => {
          output += chunk
          const port = output.match(/^B09_READY=(\d+)\r?$/m)?.[1]
          if (port) {
            clearTimeout(timeout)
            resolve(`http://127.0.0.1:${port}`)
          }
        })
        server.once('error', cause => { clearTimeout(timeout); reject(cause) })
        server.once('exit', code => { clearTimeout(timeout); reject(new Error(`B09 API 已退出 (${code})。\n${log}`)) })
      })
      await use(address)
    } finally {
      if (address) {
        await fetch(address + '/__b09_test/shutdown', { method: 'POST', signal: AbortSignal.timeout(5_000) })
          .catch(() => server.kill())
      } else {
        server.kill()
      }
      const kill = setTimeout(() => server.kill(), 5_000)
      await closed
      clearTimeout(kill)
    }
  }, { scope: 'worker' }],
})

async function createExploration(request: APIRequestContext, backend: string, target: string): Promise<Exploration> {
  const response = await request.post(backend + '/api/v1/explorations', {
    data: { question: '怎样学习？', conditions: { 目标: target } },
  })
  expect(response.status()).toBe(201)
  return response.json()
}

function versions(exploration: Exploration) {
  return { base_condition_version: exploration.condition_version, base_graph_version: exploration.graph_version }
}

async function lookup(request: APIRequestContext, backend: string, id: string): Promise<Exploration> {
  const response = await request.get(`${backend}/api/v1/explorations/${id}`)
  expect(response.ok()).toBe(true)
  return response.json()
}

async function connectBrowser(
  page: Page, backend: string, id: string, lose: 'before' | 'after', blockLookup = () => false,
) {
  const starts: StartRequest[] = []
  const acceptedStarts: Exploration[] = []
  const reads: string[] = []
  const path = `/api/v1/explorations/${id}/tasks/proactive`
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
  await page.route(new RegExp(`/api/v1/explorations/${id}(?:/.*)?$`), async route => {
    const direct = new URL(route.request().url())
    const url = backend + direct.pathname + direct.search
    const method = route.request().method()
    if (method === 'POST' && direct.pathname === path) {
      starts.push(route.request().postDataJSON())
      if (starts.length === 1 && lose === 'before') return route.abort('failed')
      const response = await route.fetch({ url })
      expect(response.status()).toBe(202)
      acceptedStarts.push(await response.json())
      if (starts.length === 1 && lose === 'after') return route.abort('failed')
      return route.fulfill({ response })
    }
    if (direct.pathname.startsWith(path + '/')) {
      expect(method).toBe('GET')
      reads.push(direct.pathname.split('/').at(-1)!)
      if (blockLookup()) return route.abort('failed')
    }
    return route.fulfill({ response: await route.fetch({ url }) })
  })
  await page.goto('/?exploration=' + id)
  return { starts, acceptedStarts, reads }
}

test('服务端未收到请求时，重试复用编号，即使同一探索已有其他任务', async ({ page, request, backend }) => {
  const exploration = await createExploration(request, backend, '核对来源')
  const initial = await request.post(`${backend}/api/v1/explorations/${exploration.id}/tasks/proactive`, {
    data: { request_id: randomBytes(16).toString('hex'), ...versions(exploration) },
  })
  expect(initial.status()).toBe(202)
  const previous = (await initial.json() as Exploration).task!
  await expect.poll(async () => (await lookup(request, backend, exploration.id)).task?.status).toBe('completed')

  const { starts, reads, acceptedStarts } = await connectBrowser(page, backend, exploration.id, 'before')
  const start = page.getByRole('button', { name: '主动补查一次' })
  await expect(start).toBeEnabled()
  expect(starts).toHaveLength(0)
  await start.click()
  await expect(page.locator('.condition-toast')).toContainText('网络连接中断')
  expect(reads).toEqual([starts[0].request_id])
  expect((await lookup(request, backend, exploration.id)).task?.id).toBe(previous.id)

  await page.reload()
  await expect(start).toBeEnabled()
  expect(starts).toHaveLength(1)
  await start.click()
  await expect.poll(() => acceptedStarts.length).toBe(1)
  expect(acceptedStarts[0].task?.id).not.toBe(previous.id)
  expect(starts[1]).toEqual(starts[0])
})

test('服务端已启动而响应丢失时，页面只读恢复目标和停止入口', async ({ page, request, backend }) => {
  const exploration = await createExploration(request, backend, '等待停止')
  const { starts, reads, acceptedStarts } = await connectBrowser(page, backend, exploration.id, 'after')
  await page.getByRole('button', { name: '主动补查一次' }).click()
  await expect(page.locator('.task-state')).toContainText('研究进行中')
  await expect(page.locator('.task-query')).toHaveText(acceptedStarts[0].task!.query)
  expect(reads).toEqual([starts[0].request_id])
  expect(starts).toHaveLength(1)

  await page.getByRole('button', { name: '停止补查' }).click()
  await page.getByRole('button', { name: '停止', exact: true }).click()
  await expect(page.locator('.task-state')).toContainText('已停止')
  const stopped = await lookup(request, backend, exploration.id)
  expect(stopped.task).toMatchObject({ id: acceptedStarts[0].task!.id, status: 'cancelled' })
})

test('编号确认接口不可用时，刷新仍恢复地图和停止入口并保留编号', async ({ page, request, backend }) => {
  const exploration = await createExploration(request, backend, '等待停止')
  const { starts, reads, acceptedStarts } = await connectBrowser(page, backend, exploration.id, 'after', () => true)
  await page.getByRole('button', { name: '主动补查一次' }).click()
  await expect(page.locator('.condition-toast')).toContainText('网络连接中断')
  const requestId = starts[0].request_id

  await page.reload()
  await expect(page.locator('.map-node').first()).toBeVisible()
  await expect(page.locator('.task-state')).toContainText('研究进行中')
  expect(reads).toEqual([requestId, requestId])
  expect(await page.evaluate(id => sessionStorage.getItem('prism.proactive:' + id), exploration.id)).toBe(requestId)
  expect(starts).toHaveLength(1)

  await page.getByRole('button', { name: '停止补查' }).click()
  await page.getByRole('button', { name: '停止', exact: true }).click()
  await expect(page.locator('.task-state')).toContainText('已停止')
  expect((await lookup(request, backend, exploration.id)).task)
    .toMatchObject({ id: acceptedStarts[0].task!.id, status: 'cancelled' })
})

test('另一标签页修改条件后，主动补查刷新版本并等待用户重新发起', async ({ page, request, backend }) => {
  const exploration = await createExploration(request, backend, '核对来源')
  const path = '/api/v1/explorations/' + exploration.id
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
  const attempts: StartRequest[] = []
  await page.route(new RegExp(path + '(?:/.*)?$'), async route => {
    const url = new URL(route.request().url())
    if (url.pathname.endsWith('/tasks/proactive')) attempts.push(route.request().postDataJSON())
    await route.fulfill({ response: await route.fetch({ url: backend + url.pathname }) })
  })
  await page.goto('/?exploration=' + exploration.id)
  const start = page.getByRole('button', { name: '主动补查一次' })
  await expect(start).toBeEnabled()

  const changed = await request.post(backend + path + '/conditions', {
    data: { base_condition_version: exploration.condition_version, conditions: { 目标: '理解概念' } },
  })
  expect(changed.status()).toBe(200)
  const current = await changed.json() as Exploration
  expect(current.condition_version).toBe(exploration.condition_version + 1)
  await start.click()
  await expect(page.locator('.condition-toast')).toContainText('已同步最新条件和地图')
  await expect(page.getByRole('button', { name: `修改目标与适用条件（当前条件 v${current.condition_version}）` })).toBeVisible()
  expect(attempts).toHaveLength(1)
  expect(attempts[0]).toMatchObject(versions(exploration))

  const accepted = page.waitForResponse(response => response.url().endsWith('/tasks/proactive'))
  await start.click()
  expect((await accepted).status()).toBe(202)
  expect(attempts[1]).toMatchObject(versions(current))
})

test('丢失响应的上一轮无增量时，刷新后第一次点击启动新的任务', async ({ page, request, backend }) => {
  const exploration = await createExploration(request, backend, '核对来源')
  let confirmationUnavailable = true
  const { starts, reads, acceptedStarts } = await connectBrowser(
    page, backend, exploration.id, 'after', () => confirmationUnavailable,
  )
  const start = page.getByRole('button', { name: '主动补查一次' })
  await start.click()
  await expect(page.locator('.condition-toast')).toContainText('网络连接中断')
  expect(reads).toEqual([starts[0].request_id])
  const original = acceptedStarts[0].task!
  await expect.poll(async () => (await lookup(request, backend, exploration.id)).task?.status).toBe('completed')
  expect((await lookup(request, backend, exploration.id)).graph_version).toBe(exploration.graph_version)

  confirmationUnavailable = false
  await page.reload()
  await expect(page.locator('.task-state')).toContainText('已完成')
  expect(starts).toHaveLength(1)
  expect(reads.at(-1)).toBe(starts[0].request_id)
  await start.click()
  await expect.poll(() => acceptedStarts.length).toBe(2)
  expect(acceptedStarts[1].task?.id).not.toBe(original.id)
  expect(starts[1]).toMatchObject(versions(exploration))
  expect(starts[1].request_id).not.toBe(starts[0].request_id)
})
