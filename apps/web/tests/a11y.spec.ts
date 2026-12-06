import { expect, test } from '@playwright/test'

const snapshot = {
  id: 'a11y-demo',
  question: '这条观点站得住吗？',
  conditions: { 学习目标: '独立解题', 使用方式: '先尝试，再看提示' },
  condition_version: 2,
  graph_version: 1,
  sources: [
    {
      id: 'fixture:notes-01',
      provider: 'fixture',
      title: '解题后的复盘',
      author: null,
      url: null,
      text: '我做题后先复盘，再看提示。',
      text_scope: 'excerpt'
    }
  ],
  nodes: [
    { id: 'q1', kind: 'question', text: '这条观点站得住吗？', basis: 'user_input', source_ids: [], needs_review: false },
    {
      id: 'c1',
      kind: 'claim',
      text: '复盘能帮助学生发现遗漏。',
      basis: 'source',
      source_ids: ['fixture:notes-01'],
      needs_review: false
    }
  ],
  edges: [{ id: 'e1', origin: 'c1', target: 'q1', kind: 'addresses' }],
  task: null
}

async function openSnapshot(page: import('@playwright/test').Page) {
  await page.route('**/api/v1/explorations/a11y-demo', route => route.fulfill({ json: snapshot }))
  await page.goto('/?exploration=a11y-demo')
}

test('condition dialog keeps Tab inside and returns focus to its trigger', async ({ page }) => {
  await openSnapshot(page)
  const trigger = page.locator('.condition-summary')
  await trigger.click()
  const sheet = page.locator('.condition-sheet')
  await expect(sheet).toBeVisible()

  const focusables = sheet.locator('a[href], button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])')
  const count = await focusables.count()
  const first = focusables.nth(0)
  const last = focusables.nth(count - 1)

  await expect(sheet).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(last).toBeFocused()

  await sheet.focus()
  await page.keyboard.press('Tab')
  await expect(first).toBeFocused()

  await last.focus()
  await page.keyboard.press('Tab')
  await expect(first).toBeFocused()

  await first.focus()
  await page.keyboard.press('Shift+Tab')
  await expect(last).toBeFocused()

  await page.keyboard.press('Escape')
  await expect(trigger).toBeFocused()
})

test('expanded node dialog keeps Tab inside', async ({ page }) => {
  await openSnapshot(page)
  await page.locator('.node-expand').first().click()
  const card = page.locator('.node-focus-card')
  await expect(card).toBeVisible()

  const focusables = card.locator('a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])')
  const count = await focusables.count()
  const first = focusables.nth(0)
  const last = focusables.nth(count - 1)

  await expect(card).toBeFocused()
  await page.keyboard.press('Shift+Tab')
  await expect(last).toBeFocused()

  await card.focus()
  await page.keyboard.press('Tab')
  await expect(first).toBeFocused()

  await last.focus()
  await page.keyboard.press('Tab')
  await expect(first).toBeFocused()

  await page.keyboard.press('Escape')
  await expect(page.locator('.node-focus-card')).toHaveCount(0)
})

test('condition dialog retains focus while submission disables all controls', async ({ page }) => {
  let finishRequest = () => {}
  const pending = new Promise<void>(resolve => { finishRequest = resolve })
  await page.route('**/api/v1/explorations/a11y-demo/conditions', async route => {
    await pending
    await route.fulfill({ status: 503, json: { detail: 'HTTP 503: PRISM_MODEL_API_KEY 未配置' } })
  })
  await openSnapshot(page)
  const trigger = page.locator('.condition-summary')
  await trigger.click()
  const sheet = page.locator('.condition-sheet')
  await sheet.locator('input').first().fill('考前复习')
  await sheet.locator('.condition-submit').click()

  try {
    await expect(sheet.locator('.condition-submit')).toBeDisabled()
    await expect(sheet.locator('button:enabled, input:enabled')).toHaveCount(0)
    await page.keyboard.press('Tab')
    await expect(sheet).toBeFocused()
    await page.keyboard.press('Shift+Tab')
    await expect(sheet).toBeFocused()
    await page.keyboard.press('Escape')
    await expect(sheet).toBeVisible()
  } finally {
    finishRequest()
  }

  await expect(sheet.locator('.condition-error')).toHaveText('这次没能保存条件。你填写的内容已保留，可以重试。')
  await expect(sheet.locator('input').first()).toHaveValue('考前复习')
  await page.keyboard.press('Tab')
  await expect(sheet.locator('.condition-close')).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(trigger).toBeFocused()
})
