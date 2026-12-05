import { test, expect } from './fixtures'

test.use({ missingSecret: true })

test('配置故障：缺少知乎密钥明确失败，不能算真实成功', async ({ live, request, page }) => {
  const search = await request.get(`${live.origin}/api/v1/sources/zhihu`, { params: { query: '错题复盘', limit: 1 } })
  expect(search.status()).toBe(503)
  expect((await search.json()).detail).toContain('ZHIHU_ACCESS_SECRET')
  await page.goto('/')
  const question = '缺少密钥时不能生成地图'
  await page.locator('.question-form input').fill(question)
  const pending = page.waitForResponse(r => new URL(r.url()).pathname === '/api/v1/explorations' && r.request().method() === 'POST')
  await page.locator('.question-form button').click()
  const response = await pending
  expect(response.status()).toBe(503)
  expect((await response.json()).detail).toContain('ZHIHU_ACCESS_SECRET')
  await expect(page.locator('.question-form input')).toHaveValue(question)
  await expect(page.locator('.question-form button')).toBeEnabled()
  await expect(page.locator('.question-notice')).toContainText(/密钥|ZHIHU_ACCESS_SECRET/)
  await expect(page.locator('.map-node')).toHaveCount(0)
})
