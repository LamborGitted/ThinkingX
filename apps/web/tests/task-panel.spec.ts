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
  await expect(page.getByRole('button', { name: '发起补查' })).toBeVisible()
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

test('旧快照仍展示补查结束原因', async ({ page }) => {
  const initial = structuredClone(example)
  const detail = '检索没有返回材料'
  const task = { ...demoTask, status: 'completed', detail }
  await page.route('**/api/v1/explorations/' + initial.id, route => route.fulfill({ json: { ...initial, task } }))

  await page.goto('/?exploration=' + initial.id)
  await expect(page.locator('.task-result-main')).toHaveText(detail)
})

test('没有有效新增时可以查看检索原因，复查原因只出现一次', async ({ page }) => {
  const initial = structuredClone(example)
  const finishReason = '检索返回的材料均已存在'
  const reviewReason = '请核对材料的适用范围'
  const task = {
    ...demoTask,
    status: 'completed',
    result: {
      summary: '本轮没有有效新增',
      added_nodes: 0,
      added_edges: 0,
      added_sources: 0,
      finish_reason: `${finishReason}。1 条已有观点待复查：${reviewReason}`,
      review_reasons: [reviewReason],
    },
  }
  await page.route('**/api/v1/explorations/' + initial.id, route => route.fulfill({ json: { ...initial, task } }))

  await page.goto('/?exploration=' + initial.id)
  await expect(page.locator('.task-result-main')).toHaveText(task.result.summary)
  await page.getByText('查看补查详情', { exact: true }).click()
  await expect(page.locator('.task-review').getByText(finishReason, { exact: false })).toBeVisible()
  await expect(page.locator('.task-review').getByText(reviewReason, { exact: false })).toHaveCount(1)
})

test('阶段、百分比和结构化结果来自服务端，长说明收进待复查列表', async ({ page }) => {
  const initial = structuredClone(example)
  const longDetail = '这段服务端长说明不应再直接铺在结果面板里。'
  let state = {
    ...initial,
    condition_version: 2,
    task: {
      ...demoTask,
      status: 'running',
      phase: 'searching',
      progress: 40,
      detail: '正在检索知乎材料…',
    },
  }
  const base = '/api/v1/explorations/' + initial.id
  await page.route('**' + base, route => route.fulfill({ json: state }))

  await page.goto('/?exploration=' + initial.id)
  await expect(page.locator('.task-progress-head')).toContainText('检索材料')
  await expect(page.locator('.task-progress-head')).toContainText('40%')
  await expect(page.locator('.task-bar')).not.toHaveClass(/is-indeterminate/)
  await expect(page.locator('.task-bar i')).toHaveAttribute('style', /width:\s*40%/)

  state = {
    ...state,
    task: {
      ...state.task,
      status: 'completed',
      phase: 'completed',
      progress: 100,
      detail: longDetail,
      result: {
        summary: '本轮新增 1 条观点',
        added_nodes: 1,
        added_edges: 2,
        added_sources: 1,
        review_reasons: ['理由一：样本范围有限', '理由二：作者经验不可外推'],
        finish_reason: longDetail,
      },
    },
  }
  await page.reload()
  await expect(page.locator('.task-result-main')).toContainText('+1 观点')
  await expect(page.locator('.task-result').getByText(longDetail)).toBeHidden()
  await expect(page.locator('.task-result')).not.toContainText('20 秒后淡出')
  await page.getByText('查看补查详情', { exact: true }).click()
  await expect(page.locator('.task-review').getByText(longDetail)).toBeVisible()
  await expect(page.locator('.task-review').getByText('理由一：样本范围有限')).toBeVisible()
})
