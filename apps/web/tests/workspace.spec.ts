import { expect, test } from '@playwright/test'
import example from '../../../contracts/examples/exploration.json' with { type: 'json' }

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
})

test('condition edits keep their opening version and survive a polled conflict', async ({ page }) => {
  const initial = structuredClone(example)
  const remote = { ...initial, condition_version: 3, task: null,
    conditions: { 学习目标: '通过考试', 使用方式: '和同学讨论' } }
  let state: typeof initial | typeof remote = initial
  const base = '/api/v1/explorations/' + initial.id
  await page.route('**' + base, route => route.fulfill({ json: state }))
  const submissions: { conditions: Record<string, string>, base_condition_version: number }[] = []
  await page.route('**' + base + '/conditions', async route => {
    const body = route.request().postDataJSON()
    submissions.push(body)
    if (body.base_condition_version !== state.condition_version) {
      return route.fulfill({ status: 409, json: { detail: '条件已更新' } })
    }
    state = { ...state, conditions: body.conditions, condition_version: state.condition_version + 1 }
    await route.fulfill({ json: state })
  })
  await page.goto('/?exploration=' + initial.id)
  await page.locator('.condition-version').click()
  await page.getByLabel('学习目标', { exact: true }).fill('长期掌握')
  state = remote
  await expect(page.locator('.condition-adopted')).toContainText('v3')
  await page.locator('.condition-submit').click()
  await expect.poll(() => submissions[0]?.base_condition_version).toBe(2)
  await expect(page.locator('.condition-error')).toBeVisible()
  await expect(page.getByText('服务端当前值：通过考试')).toBeVisible()
  await expect(page.getByLabel('学习目标', { exact: true })).toHaveValue('长期掌握')
  await expect(page.getByLabel('使用方式', { exact: true })).toHaveValue('和同学讨论')
  await page.locator('.condition-submit').click()
  await expect(page.locator('.condition-version')).toContainText('v4')
  expect(submissions[1]).toEqual({ base_condition_version: 3,
    conditions: { 学习目标: '长期掌握', 使用方式: '和同学讨论' } })
})

test('a late dialogue refresh cannot switch the workspace or its next action back to A', async ({ page }) => {
  const a = { ...example, id: 'A', task: null }
  const b = { ...a, id: 'B', question: '新的探索' }
  const base = '**/api/v1/explorations'
  let delayed = false
  let release!: () => void
  const pending = new Promise<void>(resolve => { release = resolve })
  await page.route(base + '/A', async route => {
    if (delayed) await pending
    await route.fulfill({ json: a })
  })
  await page.route(base + '/A/dialogues', route => {
    delayed = true
    return route.fulfill({ json: { reply: '回答', intent: 'explain', citations: [], research_goal: null } })
  })
  await page.route(base, route => route.fulfill({ json: b, status: 201 }))
  await page.route(base + '/*/messages', route => route.fulfill({ json: b }))
  await page.goto('/?exploration=A')
  await page.locator('.dialogue-form input').fill('为什么？')
  const refresh = page.waitForRequest('**/explorations/A')
  await page.locator('.dialogue-form button').click()
  await refresh
  await page.locator('#question').fill(b.question)
  await page.locator('.question-form button').click()
  await expect(page).toHaveURL(/exploration=B$/)
  const read = page.waitForResponse('**/explorations/A')
  release()
  await (await read).finished()
  await expect(page.locator('.dialogue-form input')).toBeEnabled()
  await page.locator('.conversation-form input').first().fill('保存在 B')
  const nextAction = page.waitForRequest('**/explorations/*/messages')
  await page.getByRole('button', { name: '记录问题' }).click()
  expect((await nextAction).url()).toMatch(/\/B\/messages$/)
})

test('reloading the same exploration discards an older pending dialogue', async ({ page }) => {
  const saved = { ...example, task: null }
  const base = '**/api/v1/explorations/' + saved.id
  await page.route(base, route => route.fulfill({ json: saved }))
  let release!: () => void
  const pending = new Promise<void>(resolve => { release = resolve })
  await page.route(base + '/dialogues', async route => {
    await pending
    await route.fulfill({ status: 503, json: { detail: '旧会话的错误' } })
  })
  await page.goto('/?exploration=' + saved.id)
  await page.locator('.dialogue-form input').fill('第一次提问')
  const request = page.waitForRequest(base + '/dialogues')
  await page.locator('.dialogue-form button').click()
  await request
  await page.getByRole('button', { name: '重新载入' }).click()
  await page.locator('.dialogue-form input').fill('重载后的草稿')
  const response = page.waitForResponse(base + '/dialogues')
  release()
  await (await response).finished()
  await expect(page.locator('.dialogue-error')).toHaveCount(0)
  await expect(page.locator('.dialogue-form input')).toHaveValue('重载后的草稿')
})
