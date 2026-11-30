import { expect, test } from '@playwright/test'
import example from '../../../contracts/examples/exploration.json' with { type: 'json' }

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
})

test('a conflicting field shows both values and can adopt the server one', async ({ page }) => {
  const initial = structuredClone(example)
  const remote = {
    ...initial,
    condition_version: 3,
    task: null,
    conditions: { 学习目标: '通过考试', 使用方式: '和同学讨论' },
  }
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
  await page.locator('.condition-submit').click()

  const conflict = page.locator('.condition-conflict').first()
  await expect(conflict).toBeVisible()
  await expect(conflict).toContainText('你准备提交：长期掌握')
  await expect(conflict).toContainText('服务端当前值：通过考试')
  await expect(page.locator('.condition-flag')).toHaveText('已冲突')
  await expect(page.getByLabel('使用方式', { exact: true })).toHaveValue('和同学讨论')

  await page.locator('.condition-adopt').click()

  await expect(page.getByLabel('学习目标', { exact: true })).toHaveValue('通过考试')
  await expect(page.locator('.condition-conflict')).toHaveCount(0)
  await expect(page.locator('.condition-error')).toHaveCount(0)
  await expect(page.locator('.condition-submit')).toBeDisabled()
  await expect(page.locator('.condition-submit')).toHaveText('条件未变化')
  await page.getByRole('button', { name: '取消' }).click()
  await expect(page.locator('.condition-version')).toContainText('v3')
  expect(submissions).toHaveLength(1)
  expect(submissions[0]).toEqual({
    base_condition_version: 2,
    conditions: { 学习目标: '长期掌握', 使用方式: '先尝试，再看提示' },
  })
})
