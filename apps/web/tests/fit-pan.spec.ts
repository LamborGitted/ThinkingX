import { expect, test } from '@playwright/test'
import example from '../../../contracts/examples/exploration.json' with { type: 'json' }

test('canvas supports fit, keyboard pan and background drag', async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
  await page.route('**/api/v1/explorations/' + example.id, route => route.fulfill({ json: example }))
  await page.goto('/?exploration=' + example.id)

  const canvas = page.locator('.map-canvas')
  await expect(canvas).toBeVisible()

  for (let i = 0; i < 6; i += 1) {
    await page.getByRole('button', { name: '放大地图' }).click()
  }
  await expect(canvas.evaluate(el => el.scrollWidth > el.clientWidth)).resolves.toBe(true)

  const before = await canvas.evaluate(el => el.scrollLeft)
  await canvas.focus()
  await page.keyboard.press('ArrowRight')
  await expect.poll(() => canvas.evaluate(el => el.scrollLeft)).toBeGreaterThan(before)

  const box = await canvas.boundingBox()
  if (!box) throw new Error('canvas has no box')
  const panBefore = await canvas.evaluate(el => el.scrollLeft)
  await page.mouse.move(box.x + 30, box.y + box.height - 30)
  await page.mouse.down()
  await page.mouse.move(box.x - 70, box.y + box.height - 30, { steps: 5 })
  await page.mouse.up()
  await expect.poll(() => canvas.evaluate(el => el.scrollLeft)).toBeGreaterThan(panBefore)

  await page.getByRole('button', { name: '查看地图全貌' }).click()
  await expect
    .poll(() => canvas.evaluate(el => el.scrollWidth <= el.clientWidth + 2))
    .toBe(true)
})
