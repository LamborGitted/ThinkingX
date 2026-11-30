import { expect, test } from '@playwright/test'

// 真实链路冒烟：不 mock 任何接口。后端不可用时整组跳过，方便在没有 uv / 没有密钥的机器上跑。
// 运行：
//   uv run --locked --env-file .env uvicorn apps.api.main:app --port 8000
//   npm --prefix apps/web run dev -- --host 127.0.0.1 --port 5173 --strictPort
//   npm --prefix apps/web run test:api

const API = process.env.PRISM_API_ORIGIN ?? 'http://127.0.0.1:8000'

test.beforeAll(async ({ request }) => {
  let ok = false
  try {
    const res = await request.get(`${API}/healthz`, { timeout: 3000 })
    ok = res.ok()
  } catch {
    ok = false
  }
  test.skip(!ok, `后端未启动：${API}/healthz 不可用`)
})

test('backend health and zhihu search answer with a structured response', async ({ request }) => {
  const health = await request.get(`${API}/healthz`)
  expect(health.ok()).toBe(true)

  const search = await request.get(`${API}/api/v1/sources/zhihu?query=错题本复盘&limit=3`, { timeout: 20_000 })
  expect([200, 429, 503]).toContain(search.status())
  if (search.status() === 200) {
    const body = await search.json()
    expect(Array.isArray(body)).toBe(true)
    if (body.length) {
      expect(body[0]).toMatchObject({ provider: 'zhihu' })
      expect(typeof body[0].url).toBe('string')
      expect(body[0].url.startsWith('https://')).toBe(true)
    }
  } else {
    expect((await search.json()).detail).toBeTruthy()
  }
})

test('workspace page renders in API mode without fixture data', async ({ page }) => {
  const errors: string[] = []
  page.on('console', message => {
    if (message.type() === 'error') errors.push(message.text())
  })
  await page.goto('/')
  await expect(page.locator('.question-form input')).toBeVisible()
  await expect(page.locator('.workspace-context')).toContainText('知乎研究')
  expect(errors).toEqual([])
})

test('creating an exploration either builds a map or explains why it cannot', async ({ page }) => {
  await page.goto('/')
  await page.locator('.question-form input').fill('先有鸡还是先有蛋？')

  const [response] = await Promise.all([
    page.waitForResponse(
      res => res.url().includes('/api/v1/explorations') && res.request().method() === 'POST',
      { timeout: 60_000 }
    ),
    page.locator('.question-form button').click()
  ])
  expect([201, 502, 503, 500]).toContain(response.status())

  if (response.ok()) {
    await expect(page.locator('.map-node').first()).toBeVisible({ timeout: 30_000 })
  } else {
    // 失败时留在问题页，用 role=status 说明原因（模型地址、密钥、检索）。
    await expect(page.getByRole('status').first()).toContainText(/模型|密钥|检索|失败|不可用/)
  }
})
