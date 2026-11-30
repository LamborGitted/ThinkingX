import { expect, test } from '@playwright/test'
import example from '../../../contracts/examples/exploration.json' with { type: 'json' }

const demoTask = {
  id: 'task-demo',
  query: '补查：错题复盘与提示时机',
  detail: null as string | null,
  status: 'running',
  condition_version: 2,
}

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
})

test('运行中显示已运行时长与进展，停止需要二次确认，停止后给出结果', async ({ page }) => {
  const initial = structuredClone(example)
  let state = {
    ...initial,
    condition_version: 2,
    task: { ...demoTask, detail: '正在检索知乎材料…' },
  }
  const base = '/api/v1/explorations/' + initial.id
  await page.route('**' + base, route => route.fulfill({ json: state }))
  await page.route('**' + base + '/tasks/*/stop', route => {
    state = { ...state, task: { ...state.task, status: 'cancelled', detail: '已停止补查' } }
    return route.fulfill({ json: state })
  })

  await page.goto('/?exploration=' + initial.id)
  await expect(page.locator('.task-state')).toContainText('研究进行中')
  await expect(page.locator('.task-elapsed')).toContainText(/已运行 \d+ 秒/)
  await expect(page.locator('.task-progress-text')).toContainText('正在检索知乎材料')
  await expect(page.locator('.task-progress')).toBeVisible()

  await page.getByRole('button', { name: '停止补查' }).click()
  await expect(page.locator('.task-confirm')).toContainText('停止后这一轮的结果不会写入地图')
  await expect(page.locator('.task-state')).toContainText('研究进行中')

  await page.getByRole('button', { name: '继续等待' }).click()
  await expect(page.locator('.task-confirm')).toHaveCount(0)

  await page.getByRole('button', { name: '停止补查' }).click()
  await page.getByRole('button', { name: '停止', exact: true }).click()
  await expect(page.locator('.task-state')).toContainText('已停止')
  await expect(page.locator('.task-result-main')).toContainText('已停止，本轮没有写入新内容')
  await expect(page.locator('.task-confirm')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '开始补查' })).toBeVisible()
})

test('失败时按原因给出说明，并能用同一个问题重试', async ({ page }) => {
  const initial = structuredClone(example)
  let state = {
    ...initial,
    condition_version: 2,
    task: { ...demoTask, status: 'failed', detail: '知乎检索返回 429：配额已用尽' },
  }
  const base = '/api/v1/explorations/' + initial.id
  await page.route('**' + base, route => route.fulfill({ json: state }))
  const started: { query?: string }[] = []
  await page.route('**' + base + '/tasks', route => {
    started.push(route.request().postDataJSON())
    state = { ...state, task: { ...state.task, status: 'running', detail: '正在检索知乎材料…' } }
    return route.fulfill({ status: 202, json: state })
  })

  await page.goto('/?exploration=' + initial.id)
  await expect(page.locator('.task-failure-title')).toHaveText('知乎检索暂时不可用')
  await expect(page.locator('.task-failure')).toContainText('配额已用尽或触发限流')
  await expect(page.locator('.task-result')).toHaveCount(0)

  await page.getByRole('button', { name: '按同样的问题重试' }).click()
  await expect.poll(() => started[0]?.query).toBe(demoTask.query)
  await expect(page.locator('.task-state')).toContainText('研究进行中')
})

test('完成但没有新增内容时如实说明，不虚构结果', async ({ page }) => {
  const initial = structuredClone(example)
  const state = {
    ...initial,
    condition_version: 2,
    task: { ...demoTask, status: 'completed', detail: null },
  }
  const base = '/api/v1/explorations/' + initial.id
  await page.route('**' + base, route => route.fulfill({ json: state }))

  await page.goto('/?exploration=' + initial.id)
  await expect(page.locator('.task-result-main')).toHaveText('这次补查没有新增内容')
  await expect(page.locator('.task-hint')).toContainText('换个问法')
  await expect(page.locator('.task-progress')).toHaveCount(0)
})
