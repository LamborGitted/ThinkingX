import { expect, test } from '@playwright/test'

test('plays on page load and again on reload', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' })
  const intro = page.locator('.prism-intro')
  const question = page.getByRole('textbox', { name: '探索问题' })

  await expect(intro).toBeVisible()
  await expect(intro.locator('.intro-spectrum span')).toHaveCount(7)
  await page.waitForFunction(() => {
    const badge = document.querySelector('.intro-badge')
    const anchor = document.querySelector('.brand .brand-icon')
    if (!badge || !anchor || Number(getComputedStyle(badge).opacity) < 1) return false

    const start = badge.getBoundingClientRect()
    const end = anchor.getBoundingClientRect()
    return Math.abs(start.x - end.x) < 1 && Math.abs(start.y - end.y) < 1
  }, null, { timeout: 5000 })
  await expect(intro).toHaveCount(0)
  await expect(question).toBeEditable()

  await page.reload({ waitUntil: 'domcontentloaded' })
  await expect(intro).toBeVisible()
  await expect(intro).toHaveCount(0)
  await expect(question).toBeEditable()
})

test('Tab dismisses the intro and moves focus into the workspace', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' })
  const intro = page.locator('.prism-intro')
  await expect(intro).toBeVisible()

  await page.keyboard.press('Tab')

  await expect(intro).toHaveCount(0)
  await expect(page.getByRole('link', { name: 'Prism 认知棱镜工作区' })).toBeFocused()
})

test('opens the workspace immediately with reduced motion', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.goto('/', { waitUntil: 'domcontentloaded' })

  await expect(page.getByRole('textbox', { name: '探索问题' })).toBeEditable()
  await expect(page.locator('.prism-intro')).toHaveCount(0)
})
