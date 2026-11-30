import { expect, test } from '@playwright/test'
import example from '../../../contracts/examples/exploration.json' with { type: 'json' }

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
})

test('next-step cards hand their action to the dialogue and condition sheet', async ({ page }) => {
  const snapshot = { ...structuredClone(example), task: null }
  await page.route('**/api/v1/explorations/' + snapshot.id, route => route.fulfill({ json: snapshot }))
  await page.goto('/?exploration=' + snapshot.id)

  await expect(page.locator('.next-card')).toHaveCount(2)
  await expect(page.getByRole('heading', { name: '下一步' })).toBeVisible()

  await page.getByRole('button', { name: '用它追问' }).click()
  const input = page.locator('.dialogue-form input')
  await expect(input).toHaveValue(/作者这句话的边界/)
  await expect(input).toBeFocused()

  await page.getByRole('button', { name: '调整条件' }).click()
  await expect(page.locator('.condition-sheet')).toBeVisible()
  await page.getByRole('button', { name: '取消' }).click()
  await expect(page.locator('.condition-sheet')).toHaveCount(0)

  await page.getByRole('button', { name: /收起这张卡片/ }).first().click()
  await expect(page.locator('.next-card')).toHaveCount(1)
})
