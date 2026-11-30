import { expect, test } from '@playwright/test'
import example from '../../../contracts/examples/exploration.json' with { type: 'json' }

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
})

test('a relation can be picked by click or keyboard and highlights both ends', async ({ page }) => {
  const snapshot = { ...structuredClone(example), task: null }
  await page.route('**/api/v1/explorations/' + snapshot.id, route => route.fulfill({ json: snapshot }))
  await page.goto('/?exploration=' + snapshot.id)

  const hit = page.locator('.relation-hit').first()
  await hit.evaluate(el => el.dispatchEvent(new MouseEvent('click', { bubbles: true })))
  await expect(page.locator('.node-shell.is-edge-active')).toHaveCount(2)
  await expect(page.locator('.map-caption')).toContainText('关系：回应')

  await hit.focus()
  await expect(hit).toBeFocused()
  await hit.press('Enter')
  await expect(page.locator('.node-shell.is-edge-active')).toHaveCount(0)
  await expect(page.locator('.map-caption')).not.toContainText('关系：回应')

  await hit.press('Space')
  await expect(page.locator('.node-shell.is-edge-active')).toHaveCount(2)
})
