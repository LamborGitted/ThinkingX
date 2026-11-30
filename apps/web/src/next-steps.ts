import type { components } from './api.generated'

type Exploration = components['schemas']['Exploration']
type Node = Exploration['nodes'][number]

export type CardKind = 'follow-up' | 'condition' | 'discovery'
export type CardActionKind = 'ask' | 'conditions' | 'research'

export interface CardAction {
  id: string
  label: string
  kind: CardActionKind
}

export interface NextStepCard {
  id: string
  kind: CardKind
  eyebrow: string
  title: string
  body: string
  actions: CardAction[]
  /** 追问卡片带出的话术，点动作时填进对话输入框。 */
  ask?: string
  /** 补查卡片带出的查询词，点动作时填进任务输入框。 */
  query?: string
}

export interface NextStepInput {
  snapshot: Exploration
  selected: Node | null
  delta: { nodes: number; edges: number; sources: number } | null
}

const conditionSummary = (snapshot: Exploration) =>
  Object.entries(snapshot.conditions)
    .map(([key, value]) => `${key}「${value}」`)
    .join('、')

/**
 * A08 骨架：三类卡片的本地样例。
 * 等 B08 落 `Task.result.cards` / 建议接口后，只需把 buildNextStepCards 换成消费方字段，
 * 卡片组件与动作协议不变。
 */
export function buildNextStepCards({ snapshot, selected, delta }: NextStepInput): NextStepCard[] {
  const cards: NextStepCard[] = []
  const node = selected ?? snapshot.nodes[0] ?? null

  if (node) {
    const followed = node.basis === 'source'
      ? `作者这句话的边界在哪？换一群学习者，它还成立吗？`
      : node.basis === 'inference'
        ? `这条推断需要什么材料，才能从「${node.text.slice(0, 12)}…」变成可核验的结论？`
        : `这个问题可以拆成哪几个更小的判断？`
    cards.push({
      id: `follow-up-${node.id}`,
      kind: 'follow-up',
      eyebrow: '可以继续追问',
      title: '就这条，再追一层',
      body: `围绕「${node.text.length > 26 ? `${node.text.slice(0, 26)}…` : node.text}」，先问清它成立的前提。`,
      ask: followed,
      actions: [{ id: 'ask', label: '用它追问', kind: 'ask' }],
    })
  }

  cards.push({
    id: 'condition-check',
    kind: 'condition',
    eyebrow: '条件会改变结论',
    title: '换一组条件，看看观点是否还站得住',
    body: `当前条件：${conditionSummary(snapshot) || '未设置'}。改条件不会重排已有卡片，后续补查会按新条件进行。`,
    actions: [{ id: 'conditions', label: '调整条件', kind: 'conditions' }],
  })

  if (delta) {
    const added = [
      delta.nodes ? `${delta.nodes} 个观点` : '',
      delta.sources ? `${delta.sources} 条材料` : '',
      delta.edges ? `${delta.edges} 条关系` : '',
    ].filter(Boolean).join('、')
    cards.push({
      id: 'discovery-delta',
      kind: 'discovery',
      eyebrow: '本轮新增',
      title: `补查带回了 ${added || '新内容'}`,
      body: snapshot.task?.detail || '新增部分已在地图上标为「新」，20 秒后自动淡出。',
      actions: [
        { id: 'research', label: '再补一轮', kind: 'research' },
        { id: 'ask', label: '追问新观点', kind: 'ask' },
      ],
      ask: '这轮新增的结论，和原来的主张是什么关系？',
      query: snapshot.task?.query ?? snapshot.question,
    })
  }

  return cards
}
