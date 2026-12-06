import { expect, test, type Page } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
})

async function openFixture(page: Page): Promise<void> {
  await page.goto('/')
  await expect(page.locator('.map-node').first()).toBeVisible()
}

test('first visit shows the bubble once, never auto-opens the tour', async ({ page }) => {
  await openFixture(page)
  await expect(page.locator('.tour-bubble')).toBeVisible()
  await expect(page.locator('.tour-card')).toHaveCount(0)
  await expect(page.locator('.tour-bubble')).toBeHidden({ timeout: 5000 })

  await page.reload()
  await expect(page.locator('.map-node').first()).toBeVisible()
  await expect(page.locator('.tour-bubble')).toHaveCount(0)
  await expect(page.locator('.tour-card')).toHaveCount(0)
})

test('entry always opens at step one, even after closing mid-way', async ({ page }) => {
  await openFixture(page)
  await page.locator('.tour-entry').click()
  await expect(page.locator('.tour-progress')).toHaveText('第 1 / 5 步')
  await page.locator('.tour-next').click()
  await expect(page.locator('.tour-progress')).toHaveText('第 2 / 5 步')
  await page.keyboard.press('Escape')
  await expect(page.locator('.tour-card')).toHaveCount(0)

  await page.locator('.tour-entry').click()
  await expect(page.locator('.tour-progress')).toHaveText('第 1 / 5 步')
})

test('skipping records the outcome and keeps the bubble away', async ({ page }) => {
  await openFixture(page)
  await page.locator('.tour-entry').click()
  await page.locator('.tour-close').click()
  await expect(page.locator('.tour-card')).toHaveCount(0)
  expect(await page.evaluate(() => localStorage.getItem('prism.onboarded:v1'))).toBe('skipped')

  await page.reload()
  await expect(page.locator('.map-node').first()).toBeVisible()
  await expect(page.locator('.tour-bubble')).toHaveCount(0)
  await expect(page.locator('.tour-card')).toHaveCount(0)
})

test('the last step explains the top row and hands over the question box', async ({ page }) => {
  await openFixture(page)
  await page.locator('.tour-entry').click()
  for (let i = 0; i < 4; i += 1) await page.locator('.tour-next').click()
  await expect(page.locator('.tour-progress')).toHaveText('第 5 / 5 步')
  await page.locator('.tour-next').click()
  await expect(page.locator('.tour-card')).toHaveCount(0)
  await expect(page.locator('#question')).toBeFocused()
  expect(await page.evaluate(() => localStorage.getItem('prism.onboarded:v1'))).toBe('done')
})

test('progress dots jump directly to the chosen step', async ({ page }) => {
  await openFixture(page)
  await page.locator('.tour-entry').click()
  await page.locator('.tour-dot').nth(2).click()
  await expect(page.locator('.tour-progress')).toHaveText('第 3 / 5 步')
  await expect(page.locator('.tour-title')).toHaveText('查看观点依据')
})

test('renders and opens the tour when localStorage itself is blocked', async ({ page }) => {
  await page.addInitScript(() => {
    Object.defineProperty(window, 'localStorage', {
      configurable: true,
      get() {
        throw new DOMException('blocked', 'SecurityError')
      },
    })
  })
  await openFixture(page)
  await expect(page.locator('#question')).toBeVisible()
  await page.locator('.tour-entry').click()
  await expect(page.locator('.tour-progress')).toHaveText('第 1 / 5 步')
})

test('resizing with the tour closed keeps the reading position', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 })
  await openFixture(page)
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(100)
  const before = await page.evaluate(() => window.scrollY)

  await page.setViewportSize({ width: 1200, height: 720 })
  await page.waitForTimeout(300)
  const after = await page.evaluate(() => window.scrollY)
  expect(Math.abs(after - before)).toBeLessThan(40)
})

test('the tour fits a 390px screen without horizontal scrolling', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await openFixture(page)
  await page.locator('.tour-entry').click()
  const card = page.locator('.tour-card')
  await expect(card).toBeVisible()
  const box = await card.boundingBox()
  expect(box).not.toBeNull()
  expect(box!.x).toBeGreaterThanOrEqual(0)
  expect(box!.x + box!.width).toBeLessThanOrEqual(390)
  expect(box!.y).toBeGreaterThanOrEqual(0)
  expect(await page.evaluate(() => document.body.scrollWidth)).toBe(390)
})
