import { test, expect, type Page } from '@playwright/test'
import { mkdirSync, writeFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

const shotsDir = fileURLToPath(new URL('../../../../docs/assets/a10/', import.meta.url))
mkdirSync(shotsDir, { recursive: true })

type Finding = { step: string; kind: 'copy' | 'button' | 'layout' | 'issue'; note: string }
const findings: Finding[] = []
const issues: string[] = []

function note(step: string, kind: Finding['kind'], text: string) {
  findings.push({ step, kind, note: text })
}

async function overflow(page: Page) {
  return page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
}

async function shot(page: Page, name: string) {
  await page.screenshot({ path: `${shotsDir}${name}.png`, fullPage: true })
}

test.beforeEach(async ({ page }) => {
  // 验收基线按「回访用户」截图：标掉首访气泡，避免它挡住标题区。
  await page.addInitScript(() => localStorage.setItem('prism.tour.bubble:v1', '1'))
})

test('六步验收：输入 → 地图 → 来源 → 条件 → 追问 → 补查增量', async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())

  await test.step('1 输入问题', async () => {
    // 验收基线按「回访用户」截图：标掉首访气泡，避免它挡住标题区。
    await page.addInitScript(() => localStorage.setItem('prism.tour.bubble:v1', '1'))
    await page.goto('/')
    const input = page.locator('.question-form input')
    await expect(input).toHaveValue('高中生如何使用 AI 辅助学习？')
    note('1 输入问题', 'copy', `问题输入框预填「${await input.inputValue()}」`)
    await expect(page.getByRole('button', { name: '开始探索' })).toBeVisible()
    note('1 输入问题', 'button', '搜索框 + 回车/箭头「开始探索」')
    await expect(page.locator('.prism-intro')).toHaveCount(0)
    await shot(page, 'step-1-question')
  })

  await page.getByRole('button', { name: '开始探索' }).click()

  await test.step('2 看地图', async () => {
    await expect(page.locator('.node-shell')).toHaveCount(3)
    await expect(page.locator('.relation-line')).toHaveCount(2)
    const count = (await page.locator('.map-count').innerText()).replace(/\s+/g, ' ')
    expect(count).toContain('3')
    expect(count).toContain('2')
    note('2 看地图', 'copy', `计数区文案「${count}」`)
    for (const label of ['回应', '支持', '反驳', '限定', '依赖']) {
      await expect(page.locator('.relation-legend')).toContainText(label)
    }
    note('2 看地图', 'copy', '关系图例含 5 种关系（回应/支持/反驳/限定/依赖）')
    const over = await overflow(page)
    if (over > 0) issues.push(`桌面端横向溢出 ${over}px`)
    await shot(page, 'step-2-map')
  })

  const c1 = page.locator('.node-shell').filter({ hasText: '这位学习者在完成题目后用提示复盘。' })

  await test.step('3 查看材料依据', async () => {
    await c1.locator('.map-node').click()
    await expect(page.locator('.detail-panel')).toContainText('这条观点是根据材料概括的')
    note('3 查看材料依据', 'copy', '详情先说明「这条观点是根据材料概括的」')
    await expect(page.locator('.source-card')).toHaveCount(1)
    await expect(page.locator('.source-title')).toHaveText('解题后的复盘')
    await expect(page.locator('.source-author')).toContainText('未提供')
    await expect(page.locator('.source-no-link')).toContainText('这份材料没有来源链接')
    await expect(page.locator('.source-card')).not.toContainText('fixture:notes-01')
    await expect(page.locator('.source-scope-note')).toContainText('这里只展示摘录')
    note('3 查看材料依据', 'copy', '来源卡显示标题、作者缺失提示、无链接说明和摘录范围')
    await shot(page, 'step-3-sources')
  })

  await test.step('4 改变条件', async () => {
    await page.locator('.condition-summary').click()
    const sheet = page.locator('.condition-sheet')
    await expect(sheet).toBeVisible()
    await sheet.locator('.condition-suggestion', { hasText: '理解概念' }).click()
    await expect(sheet.locator('input').first()).toHaveValue('理解概念')
    await sheet.locator('.condition-submit').click()
    await expect(sheet).toBeHidden()
    await expect(page.locator('.condition-summary')).toContainText('理解概念')
    await expect(page.locator('.condition-toast')).toContainText('条件已保存')
    note('4 改变条件', 'copy', '条件已保存。下次查找材料时会使用新条件。')
    note('4 改变条件', 'button', '选择常用答案后点「保存条件」')
    await shot(page, 'step-4-conditions')
  })

  await test.step('5 就这条继续问', async () => {
    const form = page.locator('.dialogue-form')
    await form.locator('input').fill('这条材料能说明什么？')
    await form.getByRole('button', { name: '问这条' }).click()
    const turn = page.locator('.dialogue-turn').first()
    await expect(turn).toBeVisible()
    await expect(turn.locator('.dialogue-reply')).toContainText('学习目标')
    await expect(turn.locator('.dialogue-intent')).toHaveText('解释')
    note('5 就这条继续问', 'copy', `回答复述当前条件；意图徽标「解释」`)
    await turn.locator('.dialogue-citation').first().click()
    await expect(page.locator('.source-card.is-highlighted')).toHaveCount(1)
    note('5 就这条继续问', 'button', '引用按钮 → 来源卡高亮')
    await shot(page, 'step-5-dialogue')
  })

  await test.step('6 补查并查看增量', async () => {
    const before = await c1.evaluate(el => ({ left: (el as HTMLElement).offsetLeft, top: (el as HTMLElement).offsetTop }))
    await page.locator('.sim-research').click()
    await expect(page.locator('.task-panel')).toContainText('已完成', { timeout: 15_000 })
    await expect(page.locator('.delta-strip')).toContainText('本轮补查')
    await expect(page.locator('.node-shell.is-new')).toHaveCount(1)
    await expect(page.locator('.relation-line.is-new')).toHaveCount(1)
    note('6 补查并查看增量', 'copy', `增量条文案「${(await page.locator('.delta-strip').innerText()).replace(/\s+/g, ' ')}」`)
    const after = await c1.evaluate(el => ({ left: (el as HTMLElement).offsetLeft, top: (el as HTMLElement).offsetTop }))
    if (Math.abs(before.left - after.left) > 1 || Math.abs(before.top - after.top) > 1) {
      issues.push(`补查后已有卡片位置变化：${JSON.stringify(before)} → ${JSON.stringify(after)}`)
    } else {
      note('6 补查并查看增量', 'layout', '补查后已选卡片位置未变（±1px）')
    }
    const over = await overflow(page)
    if (over > 0) issues.push(`补查后横向溢出 ${over}px`)
    await shot(page, 'step-6-delta')
  })

  writeFileSync(`${shotsDir}report.json`, JSON.stringify({ findings, issues }, null, 2))
  expect(issues, issues.join('\n')).toEqual([])
})

test('390px 窄屏：一轮不被裁切', async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.getByRole('button', { name: '开始探索' }).click()
  await expect(page.locator('.node-shell')).toHaveCount(3)

  const over = await overflow(page)
  if (over > 0) issues.push(`390px 横向溢出 ${over}px`)

  const form = page.locator('.dialogue-form')
  await form.locator('input').fill('这条材料能说明什么？')
  await form.getByRole('button', { name: '问这条' }).click()
  await expect(page.locator('.dialogue-turn').first()).toBeVisible()

  const formBox = await form.boundingBox()
  if (!formBox || formBox.y + formBox.height > 844) {
    issues.push(`390px 提问后输入框不在视口内：${JSON.stringify(formBox)}`)
  }
  await shot(page, 'mobile-after-question')
  expect(issues, issues.join('\n')).toEqual([])
})
