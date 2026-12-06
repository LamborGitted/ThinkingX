import { expect, test } from '@playwright/test'
import example from '../../../contracts/examples/exploration.json' with { type: 'json' }
import type { components } from '../src/api.generated'

type Snapshot = components['schemas']['Exploration']

const condition: components['schemas']['NextStepCard'] = {
  id: 'conditions-2', kind: 'condition', eyebrow: '适用条件', title: '检查条件是否需要调整',
  body: '当前条件：学习目标「独立解题」。',
  actions: [{ id: 'conditions', label: '调整条件', kind: 'conditions' }],
}

const followUp: components['schemas']['NextStepCard'] = {
  id: 'follow-up-c1', kind: 'follow-up', eyebrow: '可以继续追问', title: '追问观点的适用范围',
  body: example.nodes[1].text, node_id: 'c1', ask: '原文中的复盘方法在当前条件下还能沿用吗？',
  actions: [{ id: 'ask', label: '用它追问', kind: 'ask' }],
}

test.beforeEach(async ({ page }) => {
  await page.route('https://fonts.googleapis.com/**', route => route.abort())
})

test('next-step cards hand their action to the dialogue and condition sheet', async ({ page }) => {
  const snapshot = {
    ...structuredClone(example), task: null,
    next_step_cards: [followUp, condition],
  }
  await page.route('**/api/v1/explorations/' + snapshot.id, route => route.fulfill({ json: snapshot }))
  await page.goto('/?exploration=' + snapshot.id)

  await expect(page.locator('.next-card')).toHaveCount(2)
  await expect(page.getByRole('heading', { name: '下一步' })).toBeVisible()

  await page.getByRole('button', { name: '用它追问' }).click()
  const input = page.locator('.dialogue-form input')
  await expect(input).toHaveValue(followUp.ask!)
  await expect(input).toBeFocused()

  await page.getByRole('button', { name: '调整条件' }).click()
  await expect(page.locator('.condition-sheet')).toBeVisible()
  await page.getByRole('button', { name: '取消' }).click()
  await expect(page.locator('.condition-sheet')).toHaveCount(0)

  await page.getByRole('button', { name: /收起这张卡片/ }).first().click()
  await expect(page.locator('.next-card')).toHaveCount(1)
})

for (const discovery of [
  {
    scenario: 'a new point',
    point: example.nodes[2].text,
    nodeId: 'p1',
    title: '补查带回了 1 个观点、1 条材料',
    body: `新增观点「${example.nodes[2].text}」。`,
    askLabel: '追问新观点',
  },
  {
    scenario: 'independent evidence for an existing point',
    point: example.nodes[1].text,
    nodeId: 'c1',
    title: '补查带回了 1 条材料',
    body: `新增材料《高中生的独立复盘实录》为「${example.nodes[1].text}」补充了佐证。`,
    askLabel: '追问这条观点',
  },
]) {
  test(`a saved discovery shows ${discovery.scenario} after reload and keeps both actions`, async ({ page }) => {
    const researchQuery = `${discovery.point} 独立解题 先尝试，再看提示 适用范围与独立佐证`
    const question = `本轮材料如何支持或限定「${discovery.point}」？`
    const snapshot: Snapshot = {
      ...structuredClone(example) as Snapshot,
      task: { id: 'task-new', query: '初始补查主题', status: 'completed', condition_version: 2 },
      next_step_cards: [
        followUp,
        condition,
        {
          id: 'discovery-task-new', kind: 'discovery', eyebrow: '本轮新发现', title: discovery.title,
          body: discovery.body, node_id: discovery.nodeId, ask: question, query: researchQuery,
          actions: [
            { id: 'research', label: '再补一轮', kind: 'research' },
            { id: 'ask', label: discovery.askLabel, kind: 'ask' },
          ],
        },
      ],
    }
    const path = '**/api/v1/explorations/' + snapshot.id
    await page.route(path, route => route.fulfill({ json: snapshot }))
    await page.route(path + '/dialogues', route =>
      route.fulfill({ json: { reply: '已核对本轮材料。', intent: 'explain', citations: [] } }),
    )
    const card = page.locator('.next-card-discovery')
    const visibleDiscovery = card.locator('.next-card-body')
    await page.goto('/?exploration=' + snapshot.id)
    await expect(visibleDiscovery).toHaveText(discovery.body)
    await page.reload()

    await expect(card.getByRole('heading')).toHaveText(discovery.title)
    await expect(visibleDiscovery).toBeVisible()
    await expect(visibleDiscovery).toHaveText(discovery.body)
    await card.getByRole('button', { name: '再补一轮' }).click()
    const research = page.getByRole('textbox', { name: '补查问题' })
    await expect(research).toHaveValue(researchQuery)
    await expect(research).toBeFocused()
    await expect(page.getByRole('button', { name: '开始查找', exact: true })).toBeEnabled()

    await card.getByRole('button', { name: discovery.askLabel }).click()
    const dialogue = page.locator('.dialogue-form input')
    await expect(dialogue).toHaveValue(question)
    await expect(dialogue).toBeFocused()
    const submitted = page.waitForRequest(request => request.url().endsWith('/dialogues') && request.method() === 'POST')
    await dialogue.press('Enter')
    expect((await submitted).postDataJSON()).toMatchObject({ node_id: discovery.nodeId, message: question })
  })
}

test('a discovery ask unfolds and reveals its target before selecting it', async ({ page }) => {
  const base = structuredClone(example) as Snapshot
  const premise = base.nodes[2]
  const extraPremises = [2, 3, 4].map(index => ({
    ...premise,
    id: `p${index}`,
    text: `补充推断 ${index}：还需要核对适用条件。`,
  }))
  const target = {
    ...premise,
    id: 'p5',
    text: '目标推断：追问后必须在地图上可见。',
    needs_review: false,
  }
  const ask = '这个目标推断在什么条件下成立？'
  const snapshot: Snapshot = {
    ...base,
    task: { id: 'task-hidden-target', query: '补查隐藏目标', status: 'completed', condition_version: 2 },
    nodes: [...base.nodes, ...extraPremises, target],
    edges: [
      ...base.edges,
      ...extraPremises.map((node, index) => ({
        id: `e-extra-${index}`, origin: node.id, target: 'c1', kind: 'qualifies' as const,
      })),
      { id: 'e-target', origin: target.id, target: 'c1', kind: 'qualifies' as const },
    ],
    next_step_cards: [{
      id: 'discovery-hidden-target', kind: 'discovery', eyebrow: '本轮新发现', title: '补查带回 1 个观点',
      body: `新增观点「${target.text}」。`, node_id: target.id, ask, query: '隐藏目标补查',
      actions: [
        { id: 'research', label: '再补一轮', kind: 'research' },
        { id: 'ask', label: '追问新观点', kind: 'ask' },
      ],
    }],
  }
  const path = '**/api/v1/explorations/' + snapshot.id
  await page.route(path, route => route.fulfill({ json: snapshot }))
  await page.goto('/?exploration=' + snapshot.id)

  await page.getByRole('button', { name: `选择观点：${base.nodes[1].text}` }).click()
  await page.getByRole('button', { name: '收起选中卡片的分支' }).click()
  await expect(page.locator('.map-node', { hasText: target.text })).toHaveCount(0)
  await expect(page.locator('.layer-more')).toBeVisible()

  await page.locator('.next-card-discovery').getByRole('button', { name: '追问新观点' }).click()

  await expect(page.locator('.map-node.selected')).toContainText(target.text)
  await expect(page.locator('.map-node.selected')).toBeVisible()
  await expect(page.locator('.dialogue-form input')).toHaveValue(ask)
})

test('the condition card lets an empty exploration save its first adopted condition', async ({ page }) => {
  const snapshot: Snapshot = {
    ...structuredClone(example) as Snapshot,
    task: null,
    conditions: {},
    condition_version: 1,
    next_step_cards: [followUp, {
      ...condition, id: 'conditions-1', body: '尚未设置条件。可以先限定目标、人群或使用方式。',
    }],
  }
  const adopted: Snapshot = {
    ...snapshot,
    conditions: { 适用人群: '高一学生' },
    condition_version: 2,
    next_step_cards: [followUp, { ...condition, body: '当前条件：适用人群「高一学生」。' }],
  }
  const path = '**/api/v1/explorations/' + snapshot.id
  let state = snapshot
  await page.route(path, route => route.fulfill({ json: state }))
  await page.route(path + '/conditions', route => {
    state = adopted
    return route.fulfill({ json: state })
  })
  await page.goto('/?exploration=' + snapshot.id)

  const card = page.locator('.next-card-condition')
  await expect(card).toContainText('尚未设置条件')
  await card.getByRole('button', { name: '调整条件' }).click()
  const dialog = page.getByRole('dialog')
  const submit = dialog.locator('button[type="submit"]')
  await expect(dialog.getByLabel('学习目标', { exact: true })).toBeFocused()
  await expect(submit).toBeDisabled()
  const audience = dialog.getByLabel('适用人群', { exact: true })
  await audience.fill('   ')
  await expect(submit).toBeDisabled()
  await audience.fill('  高一学生  ')
  const submitted = page.waitForRequest(request => request.url().endsWith('/conditions') && request.method() === 'POST')
  await submit.click()
  expect((await submitted).postDataJSON()).toEqual({
    conditions: { 适用人群: '高一学生' },
    base_condition_version: 1,
  })
  await expect(dialog).toHaveCount(0)
  const adoptedCondition = page.locator('.condition-summary')
  await expect(adoptedCondition).toContainText('高一学生')
  await page.reload()
  await expect(adoptedCondition).toContainText('高一学生')
  await expect(card).toContainText('适用人群「高一学生」')
})
