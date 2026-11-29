import type { components } from './api.generated'

type Exploration = components['schemas']['Exploration']
type DialogueReply = components['schemas']['DialogueReply']
type SubmitDialogue = components['schemas']['SubmitDialogue']

/**
 * The dialogue endpoint answers with one reply, not a whole exploration
 * snapshot. Keep this client separate from `requestSnapshot` so a reply is
 * never parsed as a map.
 */
export class DialogueConflictError extends Error {}
export class DialogueUnavailableError extends Error {}

export class DialogueRequestError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

export interface DialogueRequest {
  nodeId: string | null
  message: string
}

const INTENT_PATTERN = {
  compare: /对比|比较|差别|区别/,
  research: /补查|查一下|还需要|有没有更多/,
}

async function errorDetail(response: Response): Promise<string> {
  try {
    const body = await response.json() as { detail?: unknown }
    if (typeof body.detail === 'string') return body.detail
  } catch {
    // A proxy or a crash can answer with HTML; fall back to the status line.
  }
  return `提问失败（HTTP ${response.status}）`
}

function readIntent(message: string): DialogueReply['intent'] {
  if (INTENT_PATTERN.compare.test(message)) return 'compare'
  if (INTENT_PATTERN.research.test(message)) return 'research'
  return 'explain'
}

function trimQuote(text: string): string {
  const clean = text.replace(/\s+/g, ' ').trim()
  return clean.length > 80 ? `${clean.slice(0, 80)}…` : clean
}

/**
 * Offline stand-in for B04. It only reshapes what the snapshot already says,
 * so the fixture can demonstrate the dialogue surface without faking research.
 */
async function simulate(snapshot: Exploration, request: DialogueRequest): Promise<DialogueReply> {
  await new Promise(resolve => setTimeout(resolve, 420))

  const node = snapshot.nodes.find(item => item.id === request.nodeId)
  const cited = snapshot.sources.filter(source => node?.source_ids.includes(source.id) ?? false)
  const intent = readIntent(request.message)
  const conditions = Object.entries(snapshot.conditions)
    .map(([key, value]) => `${key}为「${value}」`)
    .join('、')

  let reply: string
  if (!node) {
    reply = `这是一次围绕整个议题的提问。当前条件${conditions ? `是${conditions}` : '尚未记录'}；离线样例只能复述已有材料，不能补充新的检索结果。`
  } else if (node.basis === 'inference') {
    reply = `「${node.text}」是模型推断，不是作者原话。按当前条件${conditions ? `（${conditions}）` : ''}，它需要能直接支撑的材料；下面引用的段落只说明了相邻的事实。`
  } else if (node.basis === 'user_input') {
    reply = `「${node.text}」是你输入的问题本身，不是检索结果。当前条件${conditions ? `是${conditions}` : '尚未记录'}，它决定接下来该找哪类材料。`
  } else if (cited.length) {
    reply = `这条观点概括自《${cited[0].title}》。按当前条件${conditions ? `（${conditions}）` : ''}，材料说明的是这位作者的观察，不能直接推广到所有学习者。`
  } else {
    reply = `这条观点目前没有引用材料。按当前条件${conditions ? `（${conditions}）` : ''}，它只能当作待核实的假设。`
  }

  const citations = cited.slice(0, 2).map(source => ({
    source_id: source.id,
    quote: trimQuote(source.text),
  }))

  if (intent === 'research' && node) {
    return {
      reply: `${reply} 要回答这个问题，还需要专门检索「${node.text}」相关的材料。`,
      intent,
      citations,
      research_goal: `补充与「${node.text}」直接相关的材料`,
    }
  }

  return { reply, intent, citations, research_goal: null }
}

export async function ask(
  snapshot: Exploration,
  request: DialogueRequest,
  options: { fixture: boolean },
): Promise<DialogueReply> {
  if (options.fixture) return simulate(snapshot, request)

  const body: SubmitDialogue = {
    node_id: request.nodeId,
    message: request.message,
    condition_version: snapshot.condition_version,
    graph_version: snapshot.graph_version,
  }

  const response = await fetch(`/api/v1/explorations/${encodeURIComponent(snapshot.id)}/dialogues`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })

  if (!response.ok) {
    const detail = await errorDetail(response)
    if (response.status === 409) throw new DialogueConflictError(detail)
    if (response.status === 503) throw new DialogueUnavailableError(detail)
    throw new DialogueRequestError(detail, response.status)
  }

  return response.json() as Promise<DialogueReply>
}
