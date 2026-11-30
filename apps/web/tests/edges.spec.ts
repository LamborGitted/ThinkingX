import { expect, test } from '@playwright/test'

const snapshot = {
  id: 'edge-demo',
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
  edges: [
    { id: 'e1', origin: 'c1', target: 'q1', kind: 'addresses' },
    { id: 'e2', origin: 'c1', target: 'q1', kind: 'qualifies' }
  ],
  task: null
}

test('a relation can be picked by click or keyboard and highlights both ends', async ({ page }) => {
  await page.route('**/api/v1/explorations/edge-demo', route => route.fulfill({ json: snapshot }))
  await page.goto('/?exploration=edge-demo')

  const hit = page.locator('.relation-hit').first()
  await hit.evaluate(el => el.dispatchEvent(new MouseEvent('click', { bubbles: true })))
  await expect(page.locator('.node-shell.is-edge-active')).toHaveCount(2)
  await expect(page.locator('.map-caption')).toContainText('关系：')

  await hit.focus()
  await expect(hit).toBeFocused()
  await hit.press('Enter')
  await expect(page.locator('.node-shell.is-edge-active')).toHaveCount(0)

  await hit.press('Space')
  await expect(page.locator('.node-shell.is-edge-active')).toHaveCount(2)
})
