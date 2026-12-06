import { expect, test } from '@playwright/test'
import example from '../../../contracts/examples/exploration.json' with { type: 'json' }

const demoPath = '**/api/v1/explorations/demo'

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
})

test('载入期间显示骨架屏，成功后进入地图', async ({ page }) => {
  await page.route(demoPath, async route => {
    await new Promise(resolve => setTimeout(resolve, 900))
    return route.fulfill({ json: example })
  })

  const navigation = page.goto('/?exploration=demo')
  await expect(page.locator('.loading-screen')).toBeVisible()
  await expect(page.locator('.state-skeleton')).toBeVisible()
  await navigation
  await expect(page.locator('.map-panel')).toBeVisible()
})

test('探索不存在时给出专门页面与新建入口', async ({ page }) => {
  await page.route(demoPath, route => route.fulfill({ status: 404, json: { detail: '没有找到这次探索' } }))

  await page.goto('/?exploration=demo')

  const screen = page.locator('.error-screen')
  await expect(screen).toContainText('找不到这次探索')
  await expect(screen).toContainText('找不到这份地图')
  await expect(screen.getByRole('link', { name: '开始新探索' })).toBeVisible()
  // 404 is not retried: no countdown, no automatic refresh.
  await expect(screen).not.toContainText('后自动重试')
  await expect(page.locator('.state-skeleton')).toHaveCount(0)
})

test('服务端失败后可以手动重试并进入地图', async ({ page }) => {
  let calls = 0
  await page.route(demoPath, route => {
    calls += 1
    if (calls === 1) return route.fulfill({ status: 500, json: { detail: '服务临时故障' } })
    return route.fulfill({ json: example })
  })

  await page.goto('/?exploration=demo')
  await expect(page.locator('.error-screen')).toContainText('暂时打不开这份地图')

  await page.getByRole('button', { name: /立即重试/ }).click()

  await expect(page.locator('.map-panel')).toBeVisible()
  await expect(page.locator('#map-title')).toContainText('认知地图')
})

test('刷新失败时保留已有地图并提示重试', async ({ page }) => {
  let fail = false
  await page.route(demoPath, route => {
    if (fail) return route.fulfill({ status: 503, json: { detail: '服务重启中' } })
    return route.fulfill({ json: example })
  })

  await page.goto('/?exploration=demo')
  await expect(page.locator('.map-panel')).toBeVisible()

  fail = true
  await page.getByRole('button', { name: '重新载入' }).click()

  await expect(page.locator('.connection-banner')).toContainText('刷新失败')
  await expect(page.locator('.map-panel')).toBeVisible()
  await expect(page.locator('.error-screen')).toHaveCount(0)

  fail = false
  await page.getByRole('button', { name: '重新载入' }).click()
  await expect(page.locator('.connection-banner')).toHaveCount(0)
})

test('断网时提示暂停并在恢复后自动重新载入', async ({ page }) => {
  let online = true
  await page.route(demoPath, route => online
    ? route.fulfill({ json: example })
    : route.abort('internetdisconnected'))

  await page.goto('/?exploration=demo')
  await expect(page.locator('.map-panel')).toBeVisible()

  online = false
  await page.getByRole('button', { name: '重新载入' }).click()
  await expect(page.locator('.connection-banner')).toContainText('网络中断')
  await expect(page.locator('.connection-banner')).toContainText(/立即重试（\d+ 秒后自动重试）/)
  await expect(page.locator('.map-panel')).toBeVisible()

  online = true
  await page.evaluate(() => window.dispatchEvent(new Event('online')))
  await expect(page.locator('.connection-banner')).toHaveCount(0)
  await expect(page.locator('.map-panel')).toBeVisible()
})

test('刷新页面后仍能读回当前探索', async ({ page }) => {
  await page.route(demoPath, route => route.fulfill({ json: example }))

  await page.goto('/?exploration=demo')
  await expect(page.locator('.question-editor input')).toHaveValue(example.question)

  await page.reload()
  await expect(page.locator('#map-title')).toContainText('认知地图')
  await expect(page.locator('.map-node')).toHaveCount(3)
})

test('空地图说明原因并给出重新载入', async ({ page }) => {
  await page.route(demoPath, route => route.fulfill({
    json: { ...example, nodes: [], edges: [], sources: [] },
  }))

  await page.goto('/?exploration=demo')

  const empty = page.locator('.map-empty')
  await expect(empty).toContainText('这次探索还没有观点')
  await expect(empty).toContainText('换一个更具体的问题')
  await expect(page.getByRole('button', { name: '重新载入' }).first()).toBeVisible()
})
