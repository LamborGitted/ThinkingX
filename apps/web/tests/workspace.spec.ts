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
  await page.locator('.condition-summary').click()
  await page.getByLabel('学习目标', { exact: true }).fill('长期掌握')
  state = remote
  await expect(page.locator('.condition-summary')).toContainText('通过考试')
  await page.locator('.condition-submit').click()
  await expect.poll(() => submissions[0]?.base_condition_version).toBe(2)
  await expect(page.locator('.condition-error')).toBeVisible()
  await expect(page.locator('.condition-conflict').getByText('通过考试', { exact: true })).toBeVisible()
  await expect(page.getByLabel('学习目标', { exact: true })).toHaveValue('长期掌握')
  await expect(page.getByLabel('使用方式', { exact: true })).toHaveValue('和同学讨论')
  await page.locator('.condition-submit').click()
  await expect(page.locator('.condition-summary')).toContainText('长期掌握')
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
  await page.getByRole('button', { name: '加入清单' }).click()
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

test('same question asks before starting a new exploration, and keeps conditions', async ({ page }) => {
  const initial = structuredClone(example)
  const base = '/api/v1/explorations/' + initial.id
  await page.route('**' + base, route => route.fulfill({ json: initial }))
  const posts: { conditions: Record<string, string> }[] = []
  await page.route('**/api/v1/explorations', route => {
    if (route.request().method() !== 'POST') return route.continue()
    posts.push(route.request().postDataJSON())
    return route.fulfill({ status: 201, json: { ...initial, id: 'B' } })
  })
  await page.goto('/?exploration=' + initial.id)
  await page.locator('#question').fill(initial.question)
  await page.getByRole('button', { name: '开始探索' }).click()
  await expect(page.locator('.regen-notice')).toBeVisible()
  expect(posts).toHaveLength(0)
  await page.getByRole('button', { name: '按当前条件重新生成' }).click()
  await expect(page).toHaveURL(/exploration=B$/)
  expect(posts[0].conditions).toEqual(initial.conditions)
})

for (const { label, detail, expected } of [
  { label: '一般失败', detail: '模型请求失败（HTTP 502）', expected: '这次没能完成提问。可以用原问题重试。' },
  { label: '引用错误', detail: '对话引擎返回的引用编号或原句与材料不符', expected: '没能核对回答中的引用。' },
]) {
  test(`对话失败显示易懂的提示并保留草稿（${label}）`, async ({ page }) => {
    const initial = { ...structuredClone(example), task: null }
    const base = '/api/v1/explorations/' + initial.id
    await page.route('**' + base, route => route.fulfill({ json: initial }))
    await page.route('**' + base + '/dialogues', route =>
      route.fulfill({ status: 502, json: { detail } }))
    await page.goto('/?exploration=' + initial.id)
    await page.locator('.dialogue-form input').fill('这条在什么条件下不成立？')
    await page.getByRole('button', { name: '问这条' }).click()
    const error = page.locator('.dialogue-error')
    await expect(error).toContainText(expected)
    await expect(error).not.toContainText(detail)
    await expect(page.locator('.dialogue-form input')).toHaveValue('这条在什么条件下不成立？')
    await expect(page.getByRole('button', { name: '用原问题重试' })).toBeVisible()
  })
}

test('对话建议可以填到查找框，用户确认前不发起查找', async ({ page }) => {
  const initial = structuredClone(example)
  const sourcePoint = initial.nodes.find(node => node.basis === 'source')!
  const query = '错题复盘有哪些方法？'
  const snapshot = {
    ...initial,
    task: null,
    dialogues: [{
      id: 'saved-turn',
      request: { node_id: sourcePoint.id, message: query, condition_version: initial.condition_version },
      response: { reply: '可以继续找一些资料。', intent: 'research', citations: [], research_goal: query },
    }],
  }
  const base = '/api/v1/explorations/' + initial.id
  await page.route('**' + base, route => route.fulfill({ json: snapshot }))
  let starts = 0
  await page.route('**' + base + '/tasks', route => {
    starts += 1
    return route.fulfill({ status: 202, json: snapshot })
  })
  await page.goto('/?exploration=' + initial.id)
  await page.getByRole('button', { name: '填到查找框' }).click()
  const input = page.getByRole('textbox', { name: '补查问题' })
  await expect(input).toHaveValue(query)
  await expect(input).toBeFocused()
  expect(starts).toBe(0)
})
