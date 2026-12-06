import { expect, test } from '@playwright/test'

test('the empty home page can open the tour before a map exists', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('.empty-start')).toBeVisible()
  await expect(page.locator('.map-node')).toHaveCount(0)
  await expect(page.locator('.tour-entry')).toBeEnabled()

  await page.locator('.tour-entry').click()
  await expect(page.locator('.tour-progress')).toHaveText('第 1 / 5 步')
  await page.locator('.tour-next').click()
  await expect(page.locator('.tour-progress')).toHaveText('第 2 / 5 步')
  await expect(page.locator('.tour-card')).toHaveClass(/is-center/)
})

test('?tour=1 opens the tour without waiting for a generated map', async ({ page }) => {
  await page.goto('/?tour=1')
  await expect(page.locator('.tour-card')).toBeVisible()
  await expect(page.locator('.tour-progress')).toHaveText('第 1 / 5 步')
})

test('the tour is available when loading the exploration fails', async ({ page }) => {
  await page.route(/\/api\/v1\/explorations\//, route => route.abort('failed'))
  await page.goto('/?exploration=missing&tour=1')
  await expect(page.locator('.error-screen')).toBeVisible()
  await expect(page.locator('.tour-card')).toBeVisible()
  await expect(page.locator('.tour-progress')).toHaveText('第 1 / 5 步')

  await page.locator('.tour-close').click()
  await expect(page.locator('.tour-card')).toHaveCount(0)
  await page.locator('.tour-entry').click()
  await expect(page.locator('.tour-progress')).toHaveText('第 1 / 5 步')
})

test('starter examples lock while a question is being submitted', async ({ page }) => {
  await page.route(/\/api\/v1\/explorations$/, async route => {
    await new Promise(resolve => setTimeout(resolve, 600))
    await route.fulfill({
      status: 500,
      contentType: 'application/json',
      body: JSON.stringify({ detail: '模型鉴权失败' }),
    })
  })

  await page.goto('/')
  const examples = page.locator('.empty-example')
  await expect(examples.first()).toBeVisible()
  const firstQuestion = (await examples.first().textContent())!.trim()
  await examples.first().click()
  await expect(examples.first()).toBeDisabled()
  await expect(page.locator('#question')).toHaveValue(firstQuestion)
  await expect(page.locator('.question-notice')).toHaveText('这次没能生成地图。你的问题已保留，可以稍后重试。')
  await expect(page.locator('#question')).toHaveValue(firstQuestion)
})
