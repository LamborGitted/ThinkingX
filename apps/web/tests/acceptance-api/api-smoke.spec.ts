import { writeFile } from 'node:fs/promises'
import { setTimeout as delay } from 'node:timers/promises'
import type { APIResponse, Response } from '@playwright/test'
import type { components } from '../../src/api.generated'
import { webOrigin } from '../../scripts/live-server.mjs'
import { test, expect } from './fixtures'

type Snapshot = components['schemas']['Exploration']
type Reply = components['schemas']['DialogueReply']
const graph = (snapshot: Snapshot) => ({
  nodes: snapshot.nodes, edges: snapshot.edges, sources: snapshot.sources, graph_version: snapshot.graph_version,
})
const normalize = (text: string) => text.replace(/\s+/gu, ' ').trim()

function verifySnapshot(snapshot: Snapshot) {
  expect(snapshot.id).toBeTruthy()
  expect(snapshot.condition_version).toBeGreaterThanOrEqual(1)
  expect(snapshot.graph_version).toBeGreaterThanOrEqual(1)
  for (const rows of [snapshot.nodes, snapshot.edges, snapshot.sources]) {
    expect(new Set(rows.map(row => row.id)).size, '编号必须唯一').toBe(rows.length)
  }
  const nodes = new Set(snapshot.nodes.map(node => node.id))
  const sources = new Map(snapshot.sources.map(source => [source.id, source]))
  for (const source of snapshot.sources) {
    expect(source.provider).toBe('zhihu')
    expect(source.text.trim()).not.toBe('')
    expect(source.url).toMatch(/^https?:\/\//)
  }
  for (const node of snapshot.nodes) {
    if (node.basis === 'source') expect(node.source_ids.length).toBeGreaterThan(0)
    for (const id of node.source_ids) expect(sources.has(id), `无效材料引用 ${id}`).toBe(true)
  }
  for (const edge of snapshot.edges) {
    expect(nodes.has(edge.origin) && nodes.has(edge.target), `无效关系 ${edge.id}`).toBe(true)
    expect(edge.origin).not.toBe(edge.target)
  }
  for (const turn of snapshot.dialogues ?? []) {
    for (const citation of turn.response.citations) {
      expect(sources.has(citation.source_id)).toBe(true)
      expect(normalize(citation.quote)).not.toBe('')
      expect(normalize(sources.get(citation.source_id)!.text)).toContain(normalize(citation.quote))
    }
  }
  for (const card of snapshot.next_step_cards ?? []) {
    for (const action of card.actions) {
      if (action.kind === 'ask') {
        expect(nodes.has(card.node_id!)).toBe(true)
        expect(card.ask?.trim()).toBeTruthy()
      }
      if (action.kind === 'research') expect(card.query?.trim()).toBeTruthy()
    }
  }
}

async function json<T>(response: APIResponse | Response, status: number): Promise<T> {
  expect(response.status(), `${new URL(response.url()).pathname} 应返回 ${status}`).toBe(status)
  return await response.json() as T
}

test('真实链路：创建、引用、条件、取消、原失败目标、增量、卡片与重启恢复', async ({ live, page, request }, info) => {
  test.setTimeout(240_000)
  const pageErrors: string[] = []
  page.on('pageerror', error => pageErrors.push(error.message))
  const record = async (name: string, value: unknown) => {
    const path = info.outputPath(`${name}.json`)
    await writeFile(path, JSON.stringify(value, null, 2))
    await info.attach(name, { path, contentType: 'application/json' })
  }
  const shot = async (name: string) => {
    const path = info.outputPath(`${name}.png`)
    await page.screenshot({ path, fullPage: true })
    await info.attach(name, { path, contentType: 'image/png' })
  }
  let snapshot!: Snapshot
  let path = ''
  const load = async () => json<Snapshot>(await request.get(`${live.origin}${path}`), 200)

  await test.step('创建必须 201，不能把空材料地图或 5xx 当成功', async () => {
    const health = await json<{ status: string }>(await request.get(`${live.origin}/healthz`), 200)
    expect(health.status).toBe('ok')
    await page.goto('/')
    await expect(page.locator('.workspace-context')).toContainText('知乎研究')
    await page.locator('.question-form input').fill('高中生如何使用 AI 辅助学习？')
    const pending = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/explorations' && r.request().method() === 'POST', { timeout: 120_000 })
    await page.locator('.question-form button').click()
    const response = await pending
    await record('create-response', { status: response.status(), body: await response.json() })
    snapshot = await json<Snapshot>(response, 201)
    verifySnapshot(snapshot)
    expect(snapshot.sources.length).toBeGreaterThan(0)
    expect(snapshot.nodes.some(node => node.basis === 'source')).toBe(true)
    expect(snapshot.conditions).toEqual({ 学习目标: '独立解题', 使用方式: '先尝试，再看提示' })
    expect(snapshot.task).toBeNull()
    path = `/api/v1/explorations/${snapshot.id}`
    expect(await load()).toEqual(snapshot)
    await expect(page).toHaveURL(new RegExp(`exploration=${snapshot.id}`))
    // 地图按层折叠；不能把可见节点数等同于快照节点总数。
    await expect(page.locator('.map-node').first()).toBeVisible()
    for (const node of snapshot.nodes) {
      expect.soft(node.text, 'B：不能将空值占位符显示为资料缺口').not.toMatch(/^资料缺口[：:]\s*(null|none|undefined)\s*$/i)
    }
    await shot('01-map')
  })

  await test.step('来源与真实节点对话：引用必须存在且逐字来自材料', async () => {
    await expect(page.locator('.source-card').first()).toBeVisible()
    const href = await page.locator('.source-card a[href]').first().getAttribute('href')
    expect(snapshot.sources.some(source => source.url === href)).toBe(true)
    const selectedText = await page.locator('.map-node.selected').innerText()
    const input = page.locator('.dialogue-form input')
    const message = '这条建议要求我先做什么？请只解释这条材料，不补查。'
    await input.fill(message)
    const pending = page.waitForResponse(r => r.url().endsWith('/dialogues') && r.request().method() === 'POST', { timeout: 90_000 })
    await input.press('Enter')
    const response = await pending
    const body = await response.json()
    await record('dialogue-response', { status: response.status(), body })
    expect.soft(response.status(), '真实对话必须成功，502 不能算通过').toBe(200)
    if (response.status() === 200) {
      const reply = body as Reply
      expect(reply.reply.trim()).not.toBe('')
      expect(reply.citations.length).toBeGreaterThan(0)
      const payload = response.request().postDataJSON()
      expect(selectedText).toContain(snapshot.nodes.find(node => node.id === payload.node_id)!.text)
      snapshot = await load()
      expect(snapshot.dialogues?.at(-1)?.request.message).toBe(message)
      expect(snapshot.dialogues?.at(-1)?.response).toEqual(reply)
      verifySnapshot(snapshot)
    }
  })

  await test.step('采用新条件，旧条件请求被拒绝', async () => {
    const before = snapshot
    await page.locator('.next-card-condition').getByRole('button', { name: '调整条件' }).click()
    const dialog = page.getByRole('dialog')
    await dialog.getByLabel('学习目标', { exact: true }).fill('理解概念')
    const pending = page.waitForResponse(r => r.url().endsWith('/conditions') && r.request().method() === 'POST', { timeout: 90_000 })
    await dialog.locator('button[type=submit]').click()
    snapshot = await json<Snapshot>(await pending, 200)
    expect(snapshot.condition_version).toBe(before.condition_version + 1)
    expect(snapshot.conditions).toEqual({ ...before.conditions, 学习目标: '理解概念' })
    verifySnapshot(snapshot)
    expect.soft(snapshot.next_step_cards?.some(card => card.body.includes('自动分析暂不可用')),
      '条件分析降级不能计为模型成功').toBe(false)
    await expect(dialog).toHaveCount(0)
    await expect(page.locator('.next-card-condition')).toContainText('学习目标「理解概念」')
    const stale = await request.post(`${live.origin}${path}/tasks`, {
      data: { query: '旧条件不可提交', base_condition_version: before.condition_version },
    })
    expect(stale.status()).toBe(409)
    expect(await load()).toEqual(snapshot)
    await record('conditions', snapshot)
  })

  await test.step('重复启动去重，取消反馈与短观察窗口内无迟到改图', async () => {
    const before = await load()
    const data = { query: '高中生 AI 提示式辅导 概念理解 独立作答 学习效果', base_condition_version: before.condition_version }
    const started = await json<Snapshot>(await request.post(`${live.origin}${path}/tasks`, { data }), 202)
    expect(started.task?.status).toBe('running')
    const repeated = await json<Snapshot>(await request.post(`${live.origin}${path}/tasks`, { data }), 202)
    expect(repeated.task?.id).toBe(started.task?.id)
    expect((await request.post(`${live.origin}${path}/tasks`, { data: { ...data, query: '另一个目标' } })).status()).toBe(409)
    await page.reload()
    await page.getByRole('button', { name: '停止补查', exact: true }).click()
    const pending = page.waitForResponse(r => r.url().endsWith('/stop') && r.request().method() === 'POST')
    await page.getByRole('button', { name: '停止', exact: true }).click()
    const stopped = await json<Snapshot>(await pending, 200)
    expect(stopped.task?.status).toBe('cancelled')
    expect(graph(stopped)).toEqual(graph(before))
    await expect(page.locator('.task-state')).toContainText('已停止')
    // 有限观察仅验证这两秒；任意迟到提交由后端确定性并发测试覆盖。
    const until = Date.now() + 2000
    do {
      snapshot = await load()
      expect(snapshot.task?.status).toBe('cancelled')
      expect(graph(snapshot)).toEqual(graph(before))
      await delay(250)
    } while (Date.now() < until)
    await record('cancelled', snapshot)
  })

  for (const [name, query, requireNew] of [
    ['original-target', '高中生 AI 提示式辅导 概念理解 独立作答 学习效果', false],
    ['writing-target', '高中生 AI 作文 提纲 素材 独立写作', true],
  ] as const) {
    await test.step(`真实补查：${name}`, async () => {
      const before = await load()
      await page.getByRole('textbox', { name: '补查问题', exact: true }).fill(query)
      const pending = page.waitForResponse(r => r.url().endsWith('/tasks') && r.request().method() === 'POST')
      await page.locator('.task-panel button[type=submit]').click()
      const started = await json<Snapshot>(await pending, 202)
      await expect.poll(async () => {
        snapshot = await load()
        expect(snapshot.task?.id).toBe(started.task?.id)
        return snapshot.task?.status
      }, { timeout: 90_000, intervals: [250, 500, 1000] }).toMatch(/^(completed|failed|cancelled)$/)
      await record(name, snapshot)
      verifySnapshot(snapshot)
      expect.soft(snapshot.task?.status, `${name}: ${snapshot.task?.detail}`).toBe('completed')
      if (snapshot.task?.status !== 'completed') {
        expect(graph(snapshot)).toEqual(graph(before))
      } else {
        const delta = Object.fromEntries((['nodes', 'edges', 'sources'] as const).map(key =>
          [key, snapshot[key].filter(row => !before[key].some(old => old.id === row.id)).length],
        ))
        for (const source of before.sources) expect(snapshot.sources).toContainEqual(source)
        for (const edge of before.edges) expect(snapshot.edges).toContainEqual(edge)
        let addedCitations = 0
        for (const node of before.nodes) {
          const after = snapshot.nodes.find(item => item.id === node.id)!
          expect(after).toMatchObject({ id: node.id, text: node.text, basis: node.basis, kind: node.kind })
          expect(after.source_ids).toEqual(expect.arrayContaining(node.source_ids))
          addedCitations += after.source_ids.length - node.source_ids.length
        }
        const changed = JSON.stringify([snapshot.nodes, snapshot.edges, snapshot.sources]) !==
          JSON.stringify([before.nodes, before.edges, before.sources])
        expect(snapshot.graph_version).toBe(before.graph_version + (changed ? 1 : 0))
        expect(snapshot.next_step_cards?.some(card => card.kind === 'discovery')).toBe(changed)
        if (requireNew) {
          expect.soft(delta.sources, '本轮验收需要一条实际新增材料，不能以无新增替代增量成功').toBeGreaterThan(0)
          expect.soft(delta.nodes + addedCitations, '需要新增观点或独立佐证').toBeGreaterThan(0)
        }
        await record(`${name}-delta`, { ...delta, addedCitations, graphChanged: changed })
      }
      await page.reload()
      await expect(page.locator('.task-state')).toContainText(/已完成|失败|已停止/)
      const discovery = snapshot.next_step_cards?.find(card => card.kind === 'discovery')
      if (discovery) {
        const card = page.locator('.next-card-discovery')
        await expect(card.locator('.next-card-body')).toHaveText(discovery.body)
        await card.getByRole('button', { name: '再补一轮' }).click()
        await expect(page.getByRole('textbox', { name: '补查问题', exact: true })).toHaveValue(discovery.query!)
        if (discovery.ask) {
          await card.getByRole('button', { name: /追问/ }).click()
          await expect(page.locator('.dialogue-form input')).toHaveValue(discovery.ask)
          await expect(page.locator('.dialogue-form input')).toBeFocused()
          await expect.soft(page.locator('.map-node.selected'),
            'A：追问新观点必须展开并显示目标节点，不能仅修改隐藏节点的选择状态',
          ).toContainText(snapshot.nodes.find(node => node.id === discovery.node_id)!.text, { timeout: 1000 })
        }
      }
      await shot(name)
    })
  }

  await test.step('真实服务重启、刷新和窄屏恢复', async () => {
    const before = await load()
    await live.restart()
    snapshot = await load()
    expect(snapshot).toEqual(before)
    await page.reload()
    await expect(page.locator('.next-card-condition')).toContainText('学习目标「理解概念」')
    await page.setViewportSize({ width: 390, height: 844 })
    await expect(page.locator('.map-node').first()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth)).toBe(false)
    expect(pageErrors).toEqual([])
    await shot('mobile-restored')
    await record('restored', snapshot)
    const result = { url: `${webOrigin}/?exploration=${snapshot.id}`, database: info.outputPath('prism.sqlite3'),
      errors: info.errors.map(error => error.message), restartRestored: true }
    await record('result', result)
    console.log(`验收证据：${info.outputPath('result.json')}`)
  })
})
