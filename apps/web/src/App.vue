<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { gsap } from 'gsap'
import { Draggable } from 'gsap/Draggable'
import { InertiaPlugin } from 'gsap/InertiaPlugin'
import type { components } from './api.generated'
import SourceCard from './components/SourceCard.vue'
import NextStepCard from './components/NextStepCard.vue'
import TourCard from './components/TourCard.vue'
import { ConditionConflictError, ConditionRequestError, submitConditions as submitConditionChange } from './condition-service'
import { ask as askDialogue, DialogueConflictError, DialogueRequestError, DialogueUnavailableError } from './dialogue-service'
import { diffGraph } from './map/diff'
import {
  canvasHeightFor,
  clampZoom,
  descendantsOf,
  edgePath as buildEdgePath,
  fitZoom,
  hiddenCountFor,
  hiddenNodes,
  LAYER_ORDER,
  layerXFor,
  mobileSlots,
  placeDesktop,
  spreadFans,
} from './map/layout'
import { buildFixtureNextStepCards, type CardAction, type NextStepCard as NextStepCardData } from './next-steps'
import { createTourStore, resolveTourStorage, shouldOpenFromUrl, shouldResetFromUrl, TOUR_STEPS, type TourOutcome, type TourRect, type TourStep } from './onboarding'

gsap.registerPlugin(Draggable, InertiaPlugin)

type Exploration = components['schemas']['Exploration']
type Node = Exploration['nodes'][number]
type Edge = Exploration['edges'][number]
type DialogueReply = components['schemas']['DialogueReply']
type DialogueTurn = components['schemas']['DialogueTurn']
type StartProactiveResearch = components['schemas']['StartProactiveResearch']
type ProactiveResearchStatus = components['schemas']['ProactiveResearchStatus']
type Basis = Node['basis']

interface Point {
  x: number
  y: number
}

interface EdgeView {
  edge: Edge
  origin: Point
  target: Point
  originBasis: Node['basis']
  targetBasis: Node['basis']
  originOffset: Point
  targetOffset: Point
  fan: number
  targetFan: number
  lane: number
}

const snapshot = ref<Exploration>()
const selectedId = ref('')
const activeEdgeId = ref('')
const activeEdge = computed(() => snapshot.value?.edges.find(edge => edge.id === activeEdgeId.value) ?? null)
const activeEdgeNodeIds = computed(() => new Set(activeEdge.value ? [activeEdge.value.origin, activeEdge.value.target] : []))

function selectEdge(id: string) {
  activeEdgeId.value = activeEdgeId.value === id ? '' : id
}
const expandedId = ref('')
const locationPath = location.pathname
const fixture = import.meta.env.MODE === 'fixture'
const busy = ref(false)
const researchQuery = ref('')
let pendingProactive: { explorationId: string; requestId: string } | undefined
const taskActive = computed(() => ['queued', 'running'].includes(snapshot.value?.task?.status ?? ''))
const loading = ref(true)
const error = ref('')
const errorKind = ref<'' | 'not-found' | 'server' | 'offline' | 'bad-response'>('')
const retryingIn = ref(0)
const offline = ref(!navigator.onLine)
const syncNotice = ref('')
const lastSyncedAt = ref<Date>()
const leaveConfirm = ref(false)
const questionDraft = ref('')
const questionNotice = ref('')
const regenOpen = ref(false)
const questionStage = ref('')

const starterQuestions = [
  'AI 批改作业会让学生更依赖标准答案吗？',
  '高中生如何用 AI 辅助学习而不失去独立思考？',
  '把错题本交给 AI 整理，学生还会自己复盘吗？',
]

function startFromExample(question: string): void {
  if (busy.value || submittingConditions.value) return
  questionDraft.value = question
  void openQuestion()
}
const questionElapsed = ref(0)
let questionTicker: number | undefined
let questionStageA: number | undefined
let questionStageB: number | undefined
const conditionSheetOpen = ref(false)
const conditionBase = ref<Exploration>()
const conditionDraft = ref<Record<string, string>>({})
const conflictingFields = ref<string[]>([])
const conditionError = ref('')
const conditionNotice = ref('')
const submittingConditions = ref(false)
const conditionSheetEl = ref<HTMLElement>()
const conversationDraft = ref('')
const localQuestions = ref<string[]>([])
const dialogueDraft = ref('')
const dialogueSending = ref(false)
const dialogueError = ref('')
const dialogueRetryMessage = ref('')
const showAllQuestions = ref(false)
const expandedLayers = ref<Set<Basis>>(new Set())
const roundOf = reactive(new Map<string, number>())
const currentRound = ref(0)
const localDialogues = ref<DialogueTurn[]>([])
const highlightedSourceId = ref('')
const detailScrollEl = ref<HTMLElement>()
const dialogueFooterEl = ref<HTMLElement>()
const recentNodeIds = ref<string[]>([])
const recentEdgeIds = ref<string[]>([])
const recentSourceIds = ref<string[]>([])
const deltaNote = ref('')
const deltaReason = ref('')
const simBusy = ref(false)
const recentNodeSet = computed(() => new Set(recentNodeIds.value))
const recentEdgeSet = computed(() => new Set(recentEdgeIds.value))
const recentSourceSet = computed(() => new Set(recentSourceIds.value))
let deltaTimer: number | undefined
const zoom = ref(1)
const canvasEl = ref<HTMLElement>()
const panning = ref(false)
let suppressCanvasClick = false
let panOrigin: { x: number; y: number; left: number; top: number; moved: boolean } | null = null
const collapsedIds = ref<Set<string>>(new Set())
const dragOffsets = reactive(new Map<string, Point>())
const stageSize = ref({ w: 800, h: 520 })
const stageEl = ref<HTMLElement>()
const focusCardEl = ref<HTMLElement>()
const viewportWidth = ref(window.innerWidth)

const tourStore = createTourStore(resolveTourStorage())
const tourOpen = ref(false)
const tourIndex = ref(0)
const tourRect = ref<TourRect | null>(null)
const tourPlacement = ref<'right' | 'left' | 'bottom' | 'center'>('center')
const bubbleOpen = ref(false)
const questionHighlight = ref(false)
const tourLayerEl = ref<HTMLElement>()
const tourEntryEl = ref<HTMLElement>()
let tourReturnFocus: HTMLElement | null = null
let bubbleTimer: number | undefined
let questionHighlightTimer: number | undefined
let tourBootHandled = false

const tourStep = computed(() => TOUR_STEPS[tourIndex.value])
const tourTotal = TOUR_STEPS.length

function tourIsMobile(): boolean {
  return window.matchMedia('(max-width: 700px)').matches
}

function measureTour(): void {
  if (!tourOpen.value) return
  const step = tourStep.value
  if (!step.anchor) {
    tourRect.value = null
    tourPlacement.value = 'center'
    return
  }
  const element = document.querySelector<HTMLElement>(step.anchor)
  if (!element) {
    tourRect.value = null
    tourPlacement.value = 'center'
    return
  }
  const before = element.getBoundingClientRect()
  if (before.top < 48 || before.bottom > window.innerHeight - 16) {
    element.scrollIntoView({ block: 'center', behavior: 'auto' })
  }
  const box = element.getBoundingClientRect()
  const topbar = step.id === 'top' ? document.querySelector<HTMLElement>('.topbar') : null
  const bar = topbar?.getBoundingClientRect()
  const left = Math.max(0, Math.min(box.x, bar?.x ?? box.x))
  const top = Math.max(0, Math.min(box.y, bar?.y ?? box.y))
  const right = Math.min(window.innerWidth, Math.max(box.right, bar?.right ?? box.right))
  const bottom = Math.min(window.innerHeight, Math.max(box.bottom, bar?.bottom ?? box.bottom))
  const mobile = tourIsMobile()
  const rect = {
    x: left,
    y: top,
    w: Math.max(0, right - left),
    h: Math.max(0, mobile ? Math.min(bottom, window.innerHeight - 286) - top : bottom - top),
  }
  tourRect.value = rect
  if (mobile) {
    tourPlacement.value = 'bottom'
    return
  }
  const roomRight = window.innerWidth - (rect.x + rect.w)
  const roomLeft = rect.x
  tourPlacement.value = roomRight >= 372 ? 'right' : roomLeft >= 372 ? 'left' : 'bottom'
}

function openTour(): void {
  if (tourOpen.value) return
  closeConditions()
  if (expandedId.value) void closeFocus()
  tourReturnFocus = (document.activeElement as HTMLElement | null) ?? tourEntryEl.value ?? null
  tourIndex.value = 0
  tourStore.writeStep(0)
  tourStore.writeStep(tourIndex.value)
  bubbleOpen.value = false
  tourOpen.value = true
  document.body.style.overflow = 'hidden'
  void nextTick(() => {
    measureTour()
    tourLayerEl.value?.querySelector<HTMLElement>('.tour-next')?.focus()
  })
}

function finishTour(): void {
  tourStore.markDone('done')
  tourStore.writeStep(0)
  tourOpen.value = false
  document.body.style.overflow = ''
  const reduced = prefersReducedMotion()
  void nextTick(() => {
    window.scrollTo({ top: 0, behavior: reduced ? 'auto' : 'smooth' })
    const input = document.querySelector<HTMLInputElement>('#question')
    input?.focus({ preventScroll: true })
    questionHighlight.value = true
    window.clearTimeout(questionHighlightTimer)
    questionHighlightTimer = window.setTimeout(() => { questionHighlight.value = false }, 2600)
  })
}

function closeTour(outcome: TourOutcome = 'skipped'): void {
  if (!tourOpen.value) return
  tourStore.markDone(outcome)
  tourOpen.value = false
  document.body.style.overflow = ''
  const back = tourReturnFocus ?? tourEntryEl.value
  back?.focus({ preventScroll: true })
}

function nextTour(): void {
  if (tourIndex.value >= tourTotal - 1) {
    if (tourStep.value.primary) finishTour()
    else closeTour('done')
    return
  }
  tourIndex.value += 1
  tourStore.writeStep(tourIndex.value)
  void nextTick(measureTour)
}

function prevTour(): void {
  if (tourIndex.value === 0) return
  tourIndex.value -= 1
  tourStore.writeStep(tourIndex.value)
  void nextTick(measureTour)
}

function jumpTour(index: number): void {
  if (!tourOpen.value) return
  tourIndex.value = Math.max(0, Math.min(tourTotal - 1, index))
  tourStore.writeStep(tourIndex.value)
  void nextTick(measureTour)
}

function dismissBubble(): void {
  bubbleOpen.value = false
  tourStore.markBubbleSeen()
  window.clearTimeout(bubbleTimer)
}

function maybeStartTour(): void {
  if (tourBootHandled) return
  tourBootHandled = true
  if (shouldResetFromUrl(window.location.search)) {
    tourStore.reset()
    bubbleOpen.value = true
    tourStore.markBubbleSeen()
    window.clearTimeout(bubbleTimer)
    bubbleTimer = window.setTimeout(() => { bubbleOpen.value = false }, 3000)
    return
  }
  if (shouldOpenFromUrl(window.location.search)) {
    openTour()
    return
  }
  if (tourStore.shouldShowBubble()) {
    bubbleOpen.value = true
    tourStore.markBubbleSeen()
    window.clearTimeout(bubbleTimer)
    bubbleTimer = window.setTimeout(() => { bubbleOpen.value = false }, 3000)
  }
}


const shellEls = new Map<string, HTMLElement>()
let draggables: Draggable[] = []
let stageObserver: ResizeObserver | undefined
let focusTween: gsap.core.Tween | undefined
let closingFocus = false
let lastFocused: HTMLElement | null = null

const prefersReducedMotion = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches

const selected = computed(() => snapshot.value?.nodes.find(node => node.id === selectedId.value))
const expandedNode = computed(() => snapshot.value?.nodes.find(node => node.id === expandedId.value))
const nodeById = computed(() => new Map((snapshot.value?.nodes ?? []).map(node => [node.id, node])))
const sources = computed(() => snapshot.value?.sources.filter(source => selected.value?.source_ids.includes(source.id)) ?? [])

// Dialogue turns are scoped to the selected node; the server stores the
// request next to its reply, so a reload restores the same context.
const nodeDialogues = computed(() => {
  const all = fixture ? localDialogues.value : (snapshot.value?.dialogues ?? [])
  return all.filter(turn => (turn.request.node_id ?? '') === selectedId.value)
})

function sourceTitle(sourceId: string): string {
  return snapshot.value?.sources.find(source => source.id === sourceId)?.title ?? sourceId
}
const focusSources = computed(() => snapshot.value?.sources.filter(source => expandedNode.value?.source_ids.includes(source.id)) ?? [])
const conditionKeys = computed(() => Object.keys(conditionDraft.value))
const hasSavedConditions = computed(() => Object.keys(conditionBase.value?.conditions ?? {}).length > 0)
const conditionDirty = computed(() =>
  conditionKeys.value.some(key => conditionDraft.value[key].trim() !== (conditionBase.value?.conditions[key] ?? '')),
)
const conditionValuesText = computed(() => Object.values(snapshot.value?.conditions ?? {}).join(' / '))

// Known teaching contexts. The contract keeps conditions as free key/value pairs,
// so these are suggestions (datalist), never a closed set.
const conditionOptions: Record<string, string[]> = {
  学习目标: ['独立解题', '理解概念', '通过考试', '长期掌握'],
  使用方式: ['先尝试，再看提示', '直接看解析', '和同学讨论', '只看结论'],
}

// The same node can hold a paraphrase, a model inference, or the user's own input.
// A03 needs that difference to be readable before any citation is opened.
function provenanceFor(node: Node, cited: number) {
  if (node.basis === 'source') {
    return {
      tone: 'source',
      label: '来源概括',
      title: '来源概括：作者原话被压缩成一句',
      body: cited
        ? `这条观点概括了 ${cited} 条原文材料。下面保留原句与链接，点开就能核对上下文。`
        : '这条观点标记为来源概括，但没有引用材料；请回到检索结果核对。',
    }
  }
  if (node.basis === 'inference') {
    return {
      tone: 'inference',
      label: 'AI 推断',
      title: node.needs_review ? 'AI 推断 · 待复查：不是作者原话' : 'AI 推断：不是作者原话',
      body: cited
        ? `模型依据 ${cited} 条材料推导出这条观点，仍可能偏离原意；请先看原文再决定是否采信。`
        : '模型没有给出可核对的材料，请把这条观点当作待验证的假设。',
    }
  }
  return {
    tone: 'user_input',
    label: '你的输入',
    title: '你的输入：本轮探索的起点',
    body: '这条内容来自问题或条件，不是检索结果，因此没有可追溯的原文链接。',
  }
}

const provenance = computed(() => (selected.value ? provenanceFor(selected.value, sources.value.length) : null))
const focusProvenance = computed(() => (expandedNode.value ? provenanceFor(expandedNode.value, focusSources.value.length) : null))

const copyNotice = ref('')
let copyTimer: number | undefined
let highlightTimer: number | undefined
let conditionNoticeTimer: number | undefined
let conditionReturnFocus: HTMLElement | null = null

async function copySourceLink(url: string) {
  try {
    await navigator.clipboard.writeText(url)
    copyNotice.value = '原文链接已复制'
  } catch {
    copyNotice.value = '浏览器拒绝了复制，请打开原文后手动复制'
  }
  window.clearTimeout(copyTimer)
  copyTimer = window.setTimeout(() => { copyNotice.value = '' }, 2400)
}

const nodeLabels: Record<Node['basis'], string> = {
  user_input: '研究问题',
  source: '来源概括',
  inference: 'AI 推断',
}
const kindLabels: Record<Node['kind'], string> = {
  question: '探索问题',
  claim: '主张',
  premise: '隐含前提',
  evidence: '证据',
  counterexample: '反例',
  user_belief: '用户观点',
}
const statusLabels: Record<NonNullable<Exploration['task']>['status'], string> = {
  queued: '等待开始',
  running: '研究进行中',
  completed: '已完成',
  cancelled: '已停止',
  failed: '研究失败',
}
const intentLabels: Record<DialogueReply['intent'], string> = {
  explain: '解释',
  compare: '比较',
  research: '需补查',
}
const relationKinds: Edge['kind'][] = ['addresses', 'supports', 'rebuts', 'qualifies', 'depends_on']
const relationLabels: Record<Edge['kind'], string> = {
  addresses: '回应',
  supports: '支持',
  rebuts: '反驳',
  qualifies: '限定',
  depends_on: '依赖',
}
const relationColors: Record<Edge['kind'], string> = {
  addresses: '#9fb4c7',
  supports: '#6ed4bc',
  rebuts: '#ff977c',
  qualifies: '#e3c46a',
  depends_on: '#adadff',
}

const layerOrder: Node['basis'][] = ['user_input', 'source', 'inference']

const mobileLayout = computed(() => viewportWidth.value <= 700)

const layerX = computed(() => layerXFor(mobileLayout.value))

// Absolute y of every node, in stage pixels. Desktop keeps frozen slots, mobile
// re-flows into one column; both rules live in src/map/layout.ts with unit tests.
const layoutY = reactive(new Map<string, number>())
let layoutKey = ''

function relayout() {
  const nodes = snapshot.value?.nodes ?? []
  const key = `${snapshot.value?.id ?? ''}|${mobileLayout.value}`
  if (key !== layoutKey) {
    layoutY.clear()
    layoutKey = key
  }

  const next = mobileLayout.value
    ? mobileSlots(nodes)
    : placeDesktop(nodes, layoutY, mobileLayout.value)
  layoutY.clear()
  for (const [id, y] of next) layoutY.set(id, y)
}

watch([() => snapshot.value?.id, () => snapshot.value?.nodes, mobileLayout], relayout, { immediate: true })



const graphNodes = computed(() => (snapshot.value?.nodes ?? []).map(node => ({
  node,
  position: { x: layerX.value[node.basis], y: layoutY.get(node.id) ?? 195 },
})))

const graphEdges = computed<EdgeView[]>(() => {
  const nodes = new Map(graphNodes.value.map(item => [item.node.id, item]))
  const views: EdgeView[] = (snapshot.value?.edges ?? []).flatMap(edge => {
    const origin = nodes.get(edge.origin)
    const target = nodes.get(edge.target)
    if (!origin || !target) return []
    return [{
      edge,
      origin: origin.position,
      target: target.position,
      originBasis: origin.node.basis,
      targetBasis: target.node.basis,
      originOffset: dragOffsets.get(edge.origin) ?? { x: 0, y: 0 },
      targetOffset: dragOffsets.get(edge.target) ?? { x: 0, y: 0 },
      fan: 0,
      targetFan: 0,
      lane: 0,
    }]
  })

  return spreadFans(views)
})

const hiddenNodeIds = computed(() => hiddenNodes(snapshot.value?.edges ?? [], collapsedIds.value))

// A single column gets unreadably long on a real exploration. Keep the first
// few cards per layer and offer an explicit "show the rest" control; positions
// stay frozen while the layer is folded.
const LAYER_LIMIT = 4
const layerGroups = computed(() => {
  const groups = new Map<Basis, Array<{ id: string; y: number }>>()
  for (const item of graphNodes.value) {
    groups.set(item.node.basis, [...(groups.get(item.node.basis) ?? []), { id: item.node.id, y: item.position.y }])
  }
  for (const list of groups.values()) list.sort((a, b) => a.y - b.y)
  return groups
})

const overLimitNodeIds = computed(() => {
  const set = new Set<string>()
  for (const basis of LAYER_ORDER) {
    const list = layerGroups.value.get(basis) ?? []
    if (expandedLayers.value.has(basis) || list.length <= LAYER_LIMIT) continue
    for (const item of list.slice(LAYER_LIMIT)) set.add(item.id)
  }
  return set
})

const layerOverflow = computed(() => {
  const rows: Array<{ basis: Basis; hidden: number; x: number; y: number }> = []
  for (const basis of LAYER_ORDER) {
    const list = layerGroups.value.get(basis) ?? []
    if (expandedLayers.value.has(basis) || list.length <= LAYER_LIMIT) continue
    const last = list[LAYER_LIMIT - 1]
    rows.push({ basis, hidden: list.length - LAYER_LIMIT, x: layerX.value[basis], y: last.y + 70 })
  }
  return rows
})

const hiddenAll = computed(() => new Set([...hiddenNodeIds.value, ...overLimitNodeIds.value]))

const visibleGraphNodes = computed(() => graphNodes.value.filter(item => !hiddenAll.value.has(item.node.id)))
const visibleNodeIds = computed(() => new Set(visibleGraphNodes.value.map(item => item.node.id)))
const visibleGraphEdges = computed(() => graphEdges.value.filter(({ edge }) =>
  visibleNodeIds.value.has(edge.origin) && visibleNodeIds.value.has(edge.target),
))

// Folded layers must not leave empty canvas behind: size the stage from what is visible.
const canvasHeight = computed(() => {
  const visible = visibleGraphNodes.value
  const slots = new Map(visible.map(item => [item.node.id, item.position.y]))
  return canvasHeightFor(visible.map(item => item.node), slots, mobileLayout.value)
})
const selectedHasChildren = computed(() => snapshot.value?.edges.some(edge => edge.target === selectedId.value) ?? false)
const selectedBranchCollapsed = computed(() => collapsedIds.value.has(selectedId.value))
const hasOffsets = computed(() => dragOffsets.size > 0)

const questionList = computed<string[]>(() =>
  fixture ? localQuestions.value : (snapshot.value?.messages ?? []).map(item => item.text),
)
const visibleQuestions = computed(() =>
  showAllQuestions.value ? questionList.value : questionList.value.slice(-2),
)
const questionActionLabel = computed(() => (busy.value ? '正在处理' : '开始探索'))
const hasRounds = computed(() => roundOf.size > 0)

const focusRelations = computed(() => {
  const node = expandedNode.value
  const relations: Array<{ id: string; kind: Edge['kind']; direction: 'out' | 'in'; text: string }> = []
  if (!node) return relations
  for (const edge of snapshot.value?.edges ?? []) {
    if (edge.origin === node.id) {
      relations.push({
        id: `${edge.id}-out`,
        kind: edge.kind,
        direction: 'out',
        text: nodeById.value.get(edge.target)?.text ?? '',
      })
    } else if (edge.target === node.id) {
      relations.push({
        id: `${edge.id}-in`,
        kind: edge.kind,
        direction: 'in',
        text: nodeById.value.get(edge.origin)?.text ?? '',
      })
    }
  }
  return relations
})

function hiddenCount(nodeId: string) {
  return hiddenCountFor(nodeId, snapshot.value?.edges ?? [], hiddenNodeIds.value)
}

function toggleBranch(nodeId: string) {
  const next = new Set(collapsedIds.value)
  if (next.has(nodeId)) next.delete(nodeId)
  else next.add(nodeId)
  collapsedIds.value = next

  if (next.has(nodeId) && hiddenNodeIds.value.has(selectedId.value)) selectedId.value = nodeId
  if (hiddenNodeIds.value.has(expandedId.value)) void closeFocus(true)
}

const round = (value: number) => Math.round(value * 10) / 10

function nodeHalfSize(nodeId: string) {
  const shell = shellEls.get(nodeId)
  const width = (shell?.offsetWidth ?? 0) / 2
  const height = (shell?.offsetHeight ?? 0) / 2
  return {
    w: width || (viewportWidth.value <= 700 ? 95 : 117),
    h: height || 39,
  }
}

function edgePath({ edge, origin, target, originOffset, targetOffset, fan, targetFan, lane }: EdgeView) {
  return buildEdgePath(
    { edge, origin, target, originOffset, targetOffset, fan, targetFan, lane },
    stageSize.value.w || 800,
    nodeHalfSize(edge.origin),
    nodeHalfSize(edge.target),
  )
}

function updateStageSize() {
  const element = stageEl.value
  if (!element) return
  stageSize.value = { w: element.clientWidth || 800, h: element.clientHeight || 520 }
}

function setShellEl(nodeId: string, element: unknown) {
  if (element instanceof HTMLElement) shellEls.set(nodeId, element)
  else shellEls.delete(nodeId)
}

function setOffset(nodeId: string, x: number, y: number) {
  const previous = dragOffsets.get(nodeId)
  if (previous && Math.abs(previous.x - x) < 0.1 && Math.abs(previous.y - y) < 0.1) return
  dragOffsets.set(nodeId, { x, y })
}

function rebuildDraggables() {
  for (const draggable of draggables) draggable.kill()
  draggables = []

  for (const { node } of visibleGraphNodes.value) {
    const shell = shellEls.get(node.id)
    if (!shell) continue
    const offset = dragOffsets.get(node.id)
    gsap.set(shell, {
      xPercent: -50,
      yPercent: -50,
      x: offset?.x ?? 0,
      y: offset?.y ?? 0,
    })
  }

  const stage = stageEl.value
  if (!stage || zoom.value !== 1 || prefersReducedMotion()) return

  for (const { node } of visibleGraphNodes.value) {
    const shell = shellEls.get(node.id)
    const grip = shell?.querySelector<HTMLElement>('.node-grip')
    if (!shell || !grip) continue

    const [draggable] = Draggable.create(shell, {
      trigger: grip,
      type: 'x,y',
      inertia: true,
      bounds: stage,
      edgeResistance: 0.85,
      onPress() {
        shell.classList.add('is-dragging')
      },
      onDrag(this: Draggable) {
        setOffset(node.id, this.x, this.y)
      },
      onThrowUpdate(this: Draggable) {
        setOffset(node.id, this.x, this.y)
      },
      onRelease() {
        shell.classList.remove('is-dragging')
      },
      onThrowComplete() {
        shell.classList.remove('is-dragging')
      },
    })
    if (draggable) draggables.push(draggable)
  }
}

function resetPositions() {
  if (!dragOffsets.size) return
  const entries = [...dragOffsets.entries()]

  for (const draggable of draggables) draggable.kill()
  draggables = []

  for (const [nodeId, offset] of entries) {
    const shell = shellEls.get(nodeId)
    const proxy = { x: offset.x, y: offset.y }
    gsap.to(proxy, {
      x: 0,
      y: 0,
      duration: 0.55,
      ease: 'power3.out',
      onUpdate: () => setOffset(nodeId, proxy.x, proxy.y),
      onComplete: () => dragOffsets.delete(nodeId),
    })
    if (shell) gsap.to(shell, { x: 0, y: 0, duration: 0.55, ease: 'power3.out' })
  }

  gsap.delayedCall(0.62, () => rebuildDraggables())
}

function revealNode(nodeId: string): boolean {
  const node = nodeById.value.get(nodeId)
  if (!node) return false
  let changed = false
  if (hiddenNodeIds.value.has(nodeId)) {
    const edges = snapshot.value?.edges ?? []
    const next = new Set(collapsedIds.value)
    for (const collapsedId of collapsedIds.value) {
      if (descendantsOf(collapsedId, edges).includes(nodeId)) {
        next.delete(collapsedId)
        changed = true
      }
    }
    if (changed) collapsedIds.value = next
  }
  if (overLimitNodeIds.value.has(nodeId)) {
    expandedLayers.value = new Set([...expandedLayers.value, node.basis])
    changed = true
  }
  return changed
}

function selectNode(nodeId: string) {
  selectedId.value = nodeId
}

async function openFocus(nodeId: string) {
  if (expandedId.value === nodeId) return
  expandedId.value = nodeId
  selectedId.value = nodeId
  lastFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null
  document.body.style.overflow = 'hidden'

  await nextTick()
  const card = focusCardEl.value
  if (!card) return
  card.focus({ preventScroll: true })

  const shell = shellEls.get(nodeId)
  if (!shell || prefersReducedMotion()) return

  const from = shell.getBoundingClientRect()
  const to = card.getBoundingClientRect()
  focusTween?.kill()
  focusTween = gsap.fromTo(card, {
    x: from.left - to.left,
    y: from.top - to.top,
    scale: Math.max(0.1, from.width / to.width),
    opacity: 0.5,
  }, {
    x: 0,
    y: 0,
    scale: 1,
    opacity: 1,
    duration: 0.42,
    ease: 'power3.out',
    clearProps: 'transform,opacity',
  })
}

async function closeFocus(immediate = false) {
  if (!expandedId.value || closingFocus) return
  const nodeId = expandedId.value
  const card = focusCardEl.value
  const shell = shellEls.get(nodeId)
  const shouldAnimate = !immediate && !!card && !!shell && !prefersReducedMotion()

  if (shouldAnimate && card && shell) {
    closingFocus = true
    focusTween?.kill()
    const from = card.getBoundingClientRect()
    const to = shell.getBoundingClientRect()
    await new Promise<void>(resolve => {
      focusTween = gsap.to(card, {
        x: to.left - from.left,
        y: to.top - from.top,
        scale: Math.max(0.1, to.width / from.width),
        opacity: 0,
        duration: 0.28,
        ease: 'power2.in',
        onComplete: resolve,
      })
    })
    closingFocus = false
  }

  expandedId.value = ''
  document.body.style.overflow = ''
  if (!immediate) {
    const trigger = shell?.querySelector<HTMLElement>('.node-expand')
    ;(trigger ?? lastFocused)?.focus({ preventScroll: true })
  }
}

// A reload also starts a new generation when it reopens the same exploration.
let workspaceGeneration = 0
let activeRefresh: symbol | undefined

function resetViewState() {
  workspaceGeneration++
  activeRefresh = undefined
  dialogueSending.value = false
  expandedId.value = ''
  conditionSheetOpen.value = false
  collapsedIds.value = new Set()
  dragOffsets.clear()
  document.body.style.overflow = ''
  dialogueDraft.value = ''
  dialogueError.value = ''
  localDialogues.value = []
  highlightedSourceId.value = ''
  clearDelta()
  stopConfirmOpen.value = false
  taskResult.value = null
  taskStartedAt.value = null
  dismissedNextSteps.value = []
  regenOpen.value = false
  showAllQuestions.value = false
  expandedLayers.value = new Set()
  roundOf.clear()
  currentRound.value = 0
  dialogueRetryMessage.value = ''
  for (const shell of shellEls.values()) gsap.set(shell, { x: 0, y: 0 })
}

// A06: the task panel prefers the server's structured phase/progress/result and
// falls back to elapsed time plus `detail` for older snapshots.
const stopConfirmOpen = ref(false)
const taskStartedAt = ref<number | null>(null)
const taskResult = ref<{ nodes: number; edges: number; sources: number } | null>(null)
const lastDelta = ref<{ nodes: number; edges: number; sources: number } | null>(null)
const taskTicking = ref(0)
let taskTicker: number | undefined

const elapsedSeconds = computed(() => {
  void taskTicking.value
  return taskStartedAt.value ? Math.max(0, Math.floor((Date.now() - taskStartedAt.value) / 1000)) : 0
})
const elapsedLabel = computed(() => elapsedSeconds.value < 60
  ? `${elapsedSeconds.value} 秒`
  : `${Math.floor(elapsedSeconds.value / 60)} 分 ${elapsedSeconds.value % 60} 秒`)

watch(() => snapshot.value?.task?.status, (status, previous) => {
  if (status === 'queued' || status === 'running') {
    stopConfirmOpen.value = false
    if (taskStartedAt.value === null) taskStartedAt.value = Date.now()
    if (taskTicker === undefined) {
      taskTicker = window.setInterval(() => { taskTicking.value++ }, 1000)
    }
    return
  }
  window.clearInterval(taskTicker)
  taskTicker = undefined
  if ((previous === 'queued' || previous === 'running') && status === 'completed') {
    taskResult.value = lastDelta.value
  }
  if (status === 'failed' || status === 'cancelled') taskResult.value = null
}, { immediate: true })

const dismissedNextSteps = ref<string[]>([])
const nextStepCards = computed<NextStepCardData[]>(() => {
  const data = snapshot.value
  if (!data) return []
  const node = selected.value ?? data.nodes[0]
  const cards = fixture
    ? buildFixtureNextStepCards({ snapshot: data, selected: node ?? null, delta: lastDelta.value })
    : data.next_step_cards ?? []
  return cards.filter(card => !dismissedNextSteps.value.includes(card.id)
    && (card.kind !== 'follow-up' || card.node_id === node?.id))
})

function dismissNextStep(id: string) {
  dismissedNextSteps.value = [...dismissedNextSteps.value, id]
}

async function useCardAction(card: NextStepCardData, action: CardAction) {
  if (action.kind === 'ask') {
    if (!card.ask || !card.node_id || !nodeById.value.has(card.node_id)) return
    // The target can be behind a folded branch or beyond the per-layer preview.
    // A card action must bring it on screen, not only change the hidden selection.
    const revealed = revealNode(card.node_id)
    if (revealed || card.node_id !== selectedId.value) {
      selectNode(card.node_id)
      await nextTick()
    }
    dialogueDraft.value = card.ask
    const input = dialogueFooterEl.value?.querySelector('input')
    input?.scrollIntoView({ block: 'center', behavior: prefersReducedMotion() ? 'auto' : 'smooth' })
    input?.focus()
    return
  }
  if (action.kind === 'conditions') {
    openConditions()
    return
  }
  if (!card.query) return
  researchQuery.value = card.query
  nextTick(() => document.querySelector<HTMLInputElement>('[aria-label="补查问题"]')?.focus())
}


const taskFailure = computed(() => {
  const task = snapshot.value?.task
  if (!task || task.status !== 'failed') return null
  const detail = task.detail ?? ''
  if (/配额|限流|429|30002/i.test(detail)) {
    return { title: '知乎检索暂时不可用', hint: '配额已用尽或触发限流。可以等几分钟再试，或把问题问得更具体。' }
  }
  if (/模型|502|JSON|解析|连接/.test(detail)) {
    return { title: '模型没有给出可用结果', hint: '材料可能已检索到，但抽取观点时失败。稍后重试，或缩小问题范围。' }
  }
  if (/未配置|密钥|503/.test(detail)) {
    return { title: '服务端还没配置检索或模型', hint: '配置 ZHIHU_ACCESS_SECRET 与模型地址后重启服务。' }
  }
  if (/条件已变化|409/.test(detail)) {
    return { title: '条件已更新，这一轮被取消', hint: '按新条件重新发起补查即可。' }
  }
  return { title: '补查中途失败', hint: detail || '服务端没有给出原因。可以重试，也可以先继续读现有的地图。' }
})

const taskCompletedResult = computed(() => {
  const result = snapshot.value?.task?.result
  if (!result) return taskResult.value
  return { nodes: result.added_nodes, edges: result.added_edges, sources: result.added_sources }
})

const taskResultTotal = computed(() => {
  const value = taskCompletedResult.value
  return value ? value.nodes + value.edges + value.sources : 0
})

const taskResultSummary = computed(() => {
  const task = snapshot.value?.task
  return task?.result?.summary ?? (taskResultTotal.value ? '' : task?.detail?.trim() ?? '')
})
const taskFinishReason = computed(() => {
  const task = snapshot.value?.task
  const reason = task?.result?.finish_reason?.trim() || task?.detail?.trim() || ''
  return reason === taskResultSummary.value ? '' : reason
})
const taskReviewReasons = computed(() => (snapshot.value?.task?.result?.review_reasons ?? []).filter(reason =>
  !taskFinishReason.value.includes(reason) && !taskResultSummary.value.includes(reason),
))
const taskHasRecentDelta = computed(() => taskResultTotal.value > 0 && (
  recentNodeIds.value.length > 0 || recentEdgeIds.value.length > 0 || recentSourceIds.value.length > 0
))

const taskPhaseLabels: Record<string, string> = {
  queued: '等待开始',
  searching: '检索材料',
  extracting: '提取观点',
  linking: '梳理关系',
  reviewing: '复查引用',
  saving: '写入地图',
  completed: '完成',
}
const taskPhaseLabel = computed(() => {
  const phase = snapshot.value?.task?.phase
  return phase ? taskPhaseLabels[phase] ?? phase : ''
})
const taskHasProgress = computed(() => {
  const task = snapshot.value?.task
  return Boolean(task && task.phase && (task.status === 'queued' || task.status === 'running'))
})
const taskProgressPercent = computed(() => Math.max(0, Math.min(100, snapshot.value?.task?.progress ?? 0)))

function retryResearch() {
  const task = snapshot.value?.task
  const query = task?.trigger === 'proactive' ? task.query : researchQuery.value.trim() || task?.query || ''
  if (!query) return
  researchQuery.value = query
  researchAction()
}

// Use the previous snapshot to highlight new map content. Selection and drag
// offsets live outside the snapshot, so an incremental update never moves the view.
function clearDelta() {
  window.clearTimeout(deltaTimer)
  recentNodeIds.value = []
  recentEdgeIds.value = []
  recentSourceIds.value = []
  deltaNote.value = ''
  deltaReason.value = ''
}

function noteDelta(previous: Exploration | undefined, next: Exploration) {
  if (!previous) return
  const delta = diffGraph(previous, next)
  lastDelta.value = {
    nodes: delta.addedNodeIds.length,
    edges: delta.addedEdgeIds.length,
    sources: delta.addedSourceIds.length,
  }
  if (!delta.changed) return

  // Session-only round tracking: a completed task can only be attributed to the
  // nodes that appeared while it ran. Durable rounds need `Node.round` (R2/R7).
  if (next.task?.status === 'completed') {
    const roundNumber = currentRound.value + 1
    for (const id of delta.addedNodeIds) roundOf.set(id, roundNumber)
    currentRound.value = roundNumber
  }

  recentNodeIds.value = delta.addedNodeIds
  recentEdgeIds.value = delta.addedEdgeIds
  recentSourceIds.value = delta.addedSourceIds
  const parts = [
    delta.addedNodeIds.length ? `+${delta.addedNodeIds.length} 观点` : '',
    delta.addedEdgeIds.length ? `+${delta.addedEdgeIds.length} 关系` : '',
    delta.addedSourceIds.length ? `+${delta.addedSourceIds.length} 材料` : '',
  ].filter(Boolean)
  deltaNote.value = `本轮补查：${parts.join(' · ')}`
  deltaReason.value = next.task?.result?.summary
    ?? (delta.versionJump ? `地图 v${next.graph_version - delta.versionJump} → v${next.graph_version}` : '')
  window.clearTimeout(deltaTimer)
  deltaTimer = window.setTimeout(clearDelta, 20000)
}

function applySnapshot(next: Exploration) {
  noteDelta(snapshot.value, next)
  snapshot.value = next
}

// Fixture-only demo of an incremental research pass. It walks the same statuses
// the server would report (queued → running → completed) so the task panel can
// be reviewed offline, then appends one source, one evidence node, and the edge
// back to the research question.
async function simulateResearch() {
  const current = snapshot.value
  if (!current || simBusy.value) return
  simBusy.value = true
  const wait = (ms: number) => new Promise(resolve => window.setTimeout(resolve, ms))
  const task = current.task
  try {
    const round = current.graph_version
    if (task) {
      applySnapshot({ ...current, task: { ...task, status: 'queued', phase: 'queued', progress: 0, detail: '已提交模拟补查，等待开始…' } })
      await wait(600)
      applySnapshot({ ...current, task: { ...task, status: 'running', phase: 'searching', progress: 25, detail: '正在检索材料（离线模拟）…' } })
      await wait(900)
      applySnapshot({ ...current, task: { ...task, status: 'running', phase: 'extracting', progress: 60, detail: '正在抽取观点并写入地图（离线模拟）…' } })
      await wait(900)
    }
    const sourceId = `fixture:notes-demo-${round}`
    const nodeId = `demo-evidence-${round}`
    const question = current.nodes.find(node => node.kind === 'question') ?? current.nodes[0]
    const next: Exploration = {
      ...current,
      graph_version: round + 1,
      condition_version: current.condition_version,
      sources: [...current.sources, {
        id: sourceId,
        provider: 'fixture',
        title: `补查材料 ${round}：错题复盘与提示时机`,
        author: null,
        url: null,
        text: `第 ${round} 轮模拟补查：先复盘再提示，比直接看提示更容易保留解题步骤。这条材料只用于演示增量高亮与布局。`,
        text_scope: 'excerpt',
      }],
      nodes: [...current.nodes, {
        id: nodeId,
        kind: 'evidence',
        text: `第 ${round} 轮补查显示：复盘后再看提示，解题步骤保留得更完整。`,
        basis: 'source',
        source_ids: [sourceId],
        needs_review: false,
      }],
      edges: [...current.edges, {
        id: `demo-edge-${round}`,
        origin: nodeId,
        target: question?.id ?? current.nodes[0]?.id ?? '',
        kind: 'addresses',
      }],
      task: current.task
        ? {
            ...current.task,
            status: 'completed',
            phase: 'completed',
            progress: 100,
            detail: '新增 1 条材料、1 个观点',
            result: {
              summary: '本轮新增 1 条观点、1 条关系、1 条材料',
              added_nodes: 1,
              added_edges: 1,
              added_sources: 1,
              review_reasons: [],
              finish_reason: '新增 1 条材料、1 个观点',
            },
          }
        : current.task,
    }
    applySnapshot(next)
  } finally {
    simBusy.value = false
  }
}

class LoadError extends Error {
  kind: 'offline' | 'not-found' | 'server' | 'bad-response'
  status?: number
  constructor(kind: LoadError['kind'], message: string, status?: number) {
    super(message)
    this.name = 'LoadError'
    this.kind = kind
    this.status = status
  }
}

// Reading an exploration is the one place that decides between "still loading",
// "gone", "server trouble" and "network gone". Retries back off, and a refresh
// that fails keeps the map that is already on screen.
let retryAttempt = 0
let retryTimer: number | undefined
let retryCountdown: number | undefined
let pollFailures = 0

function clearRetryCountdown() {
  window.clearTimeout(retryTimer)
  window.clearInterval(retryCountdown)
  retryTimer = undefined
  retryCountdown = undefined
  retryingIn.value = 0
}

function scheduleRetry() {
  clearRetryCountdown()
  retryAttempt = Math.min(retryAttempt + 1, 5)
  const delay = Math.min(30, 2 ** retryAttempt)
  retryingIn.value = delay
  retryCountdown = window.setInterval(() => {
    retryingIn.value = Math.max(1, retryingIn.value - 1)
  }, 1000)
  retryTimer = window.setTimeout(() => {
    clearRetryCountdown()
    void load({ background: Boolean(snapshot.value) })
  }, delay * 1000)
}

function handleOffline() {
  offline.value = true
  syncNotice.value = '网络已断开，恢复后会自动重新载入。'
}

function handleOnline() {
  offline.value = false
  syncNotice.value = ''
  if (error.value && errorKind.value !== 'not-found') {
    void load({ background: Boolean(snapshot.value) })
  } else if (snapshot.value) {
    // Recover silently: a refresh that failed while offline left the map on screen.
    void load({ background: true })
  }
}

function onLeaveClick(event: MouseEvent) {
  if (!taskActive.value) return
  event.preventDefault()
  leaveConfirm.value = true
}

async function load(options: { background?: boolean } = {}) {
  const background = options.background === true && Boolean(snapshot.value)
  if (!background) {
    loading.value = true
    resetViewState()
  }
  error.value = ''
  errorKind.value = ''
  questionNotice.value = ''
  clearRetryCountdown()

  try {
    const id = new URL(location.href).searchParams.get('exploration')
    if (!fixture && !id) return
    const data = fixture ? await requestSnapshot('/exploration.json') : await loadExploration(id!)
    adopt(data)
    retryAttempt = 0
    pollFailures = 0
    syncNotice.value = ''
    lastSyncedAt.value = new Date()
  } catch (cause) {
    const kind = cause instanceof LoadError ? cause.kind : 'server'
    const message = cause instanceof Error ? cause.message : '无法读取探索。'
    if (background) {
      pollFailures += 1
      syncNotice.value = kind === 'offline'
        ? '网络中断，地图暂停同步；恢复后会自动重新载入。'
        : `刷新失败：${message}`
      if (kind !== 'not-found') scheduleRetry()
    } else {
      error.value = message
      errorKind.value = kind
      if (kind !== 'not-found') scheduleRetry()
    }
  } finally {
    loading.value = false
  }

  // The map only mounts after the loading screen clears, so measure it then.
  await nextTick()
  updateStageSize()
  rebuildDraggables()
}

async function requestJson<T>(path: string, payload?: object, signal?: AbortSignal): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, payload ? {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload), signal,
    } : { signal })
  } catch {
    throw new LoadError('offline', '网络连接中断，请检查网络后重试。')
  }
  if (!response.ok) {
    const detail = (await response.json().catch(() => ({}))).detail
    const fallback = response.status === 404
      ? '没有找到这次探索，链接可能已失效。'
      : response.status >= 500
        ? `服务暂时不可用（HTTP ${response.status}）。`
        : `请求失败（HTTP ${response.status}）。`
    const kind = response.status === 404 ? 'not-found' : 'server'
    throw new LoadError(kind, typeof detail === 'string' ? detail : fallback, response.status)
  }
  try {
    return await response.json()
  } catch {
    throw new LoadError('bad-response', '服务返回的数据无法读取，请稍后重试。')
  }
}

function requestSnapshot(path: string, payload?: object): Promise<Exploration> {
  return requestJson<Exploration>(path, payload)
}

function proactiveStorageKey(id: string) {
  return `prism.proactive:${id}`
}

function readStoredProactive(key: string): string | undefined {
  try {
    return sessionStorage.getItem(key) ?? undefined
  } catch {
    return undefined
  }
}

function rememberProactive(id: string, requestId: string, legacyKey?: string) {
  pendingProactive = { explorationId: id, requestId }
  try {
    sessionStorage.setItem(proactiveStorageKey(id), requestId)
    if (legacyKey) sessionStorage.removeItem(legacyKey)
  } catch {
    // The in-memory attempt still supports retries on this page.
  }
}

function clearProactive(id: string, requestId: string) {
  if (pendingProactive?.explorationId === id && pendingProactive.requestId === requestId) pendingProactive = undefined
  const key = proactiveStorageKey(id)
  try {
    if (sessionStorage.getItem(key) === requestId) sessionStorage.removeItem(key)
  } catch {
    // Storage can be disabled.
  }
}

function findProactive(id: string): string | undefined {
  return pendingProactive?.explorationId === id ? pendingProactive.requestId : readStoredProactive(proactiveStorageKey(id))
}

async function checkProactive(id: string, requestId: string): Promise<ProactiveResearchStatus> {
  const result = await requestJson<ProactiveResearchStatus>(
    `/api/v1/explorations/${encodeURIComponent(id)}/tasks/proactive/${encodeURIComponent(requestId)}`,
    undefined,
    AbortSignal.timeout(5000),
  )
  if (result.accepted) clearProactive(id, requestId)
  return result
}

async function loadExploration(id: string): Promise<Exploration> {
  const path = '/api/v1/explorations/' + encodeURIComponent(id)
  const pending = findProactive(id)
  if (pending) {
    // Keep the request ID for a later confirmation while restoring task controls.
    const status = await checkProactive(id, pending).catch(() => undefined)
    return status?.exploration ?? requestSnapshot(path)
  }
  const data = await requestSnapshot(path)
  const legacyKey = `${proactiveStorageKey(id)}:${data.condition_version}:${data.graph_version}`
  const legacy = readStoredProactive(legacyKey)
  if (!legacy) return data
  rememberProactive(id, legacy, legacyKey)
  const status = await checkProactive(id, legacy).catch(() => undefined)
  return status?.exploration ?? data
}

function adopt(data: Exploration) {
  applySnapshot(data)
  questionDraft.value = data.question
  selectedId.value = data.nodes.find(node => node.basis === 'source')?.id ?? data.nodes[0]?.id ?? ''
  researchQuery.value = data.task?.query ?? ''
}

// Re-read only while a task is active. A late poll cannot replace a newer user action.
watch(() => [snapshot.value?.id, snapshot.value?.task?.id, taskActive.value] as const, ([id, , active], _, cleanup) => {
  if (fixture || !id || !active) return
  let stopped = false
  let timer: number
  async function poll() {
    const before = snapshot.value
    if (!busy.value && !submittingConditions.value && !activeRefresh && !loading.value) {
      try {
        const data = await requestSnapshot('/api/v1/explorations/' + encodeURIComponent(id!))
        if (!stopped && before === snapshot.value && !busy.value && !submittingConditions.value && !activeRefresh && !loading.value) {
          applySnapshot(data)
          pollFailures = 0
          syncNotice.value = ''
          lastSyncedAt.value = new Date()
        }
      } catch {
        // Transient disconnect: retry the read without resubmitting the task.
        pollFailures += 1
        if (pollFailures >= 2) syncNotice.value = '同步暂停，正在重试…'
      }
    }
    if (!stopped) timer = window.setTimeout(poll, 2000)
  }
  timer = window.setTimeout(poll, 1500)
  cleanup(() => { stopped = true; window.clearTimeout(timer) })
})

function startQuestionProgress() {
  stopQuestionProgress()
  const started = Date.now()
  questionElapsed.value = 0
  questionStage.value = '正在检索知乎材料…'
  questionTicker = window.setInterval(() => {
    questionElapsed.value = Math.round((Date.now() - started) / 1000)
  }, 1000)
  questionStageA = window.setTimeout(() => { questionStage.value = '正在抽取观点并整理关系…' }, 5000)
  questionStageB = window.setTimeout(() => { questionStage.value = '正在写入地图…' }, 14000)
}

function stopQuestionProgress() {
  window.clearInterval(questionTicker)
  window.clearTimeout(questionStageA)
  window.clearTimeout(questionStageB)
  questionTicker = undefined
  questionStageA = undefined
  questionStageB = undefined
  questionStage.value = ''
}

async function openQuestion(force = false) {
  if (fixture) {
    questionNotice.value = questionDraft.value.trim() === snapshot.value?.question
      ? '已打开当前探索样例。' : '当前离线演示只包含这个问题，输入内容未提交。'
    return
  }
  const question = questionDraft.value.trim()
  if (!question || busy.value) return
  if (!force && snapshot.value && question === snapshot.value.question) {
    regenOpen.value = true
    questionNotice.value = ''
    return
  }
  busy.value = true
  regenOpen.value = false
  questionNotice.value = ''
  startQuestionProgress()
  try {
    // Keep whatever conditions the reader already adopted; a new exploration
    // must not silently fall back to the defaults.
    const conditions = snapshot.value?.conditions
      ? { ...snapshot.value.conditions }
      : { '学习目标': '独立解题', '使用方式': '先尝试，再看提示' }
    const body: components['schemas']['CreateExploration'] = { question, conditions }
    const data = await requestSnapshot('/api/v1/explorations', body)
    const url = new URL(location.href)
    url.searchParams.set('exploration', data.id)
    history.replaceState(null, '', url)
    resetViewState()
    adopt(data)
    conversationDraft.value = ''
    questionNotice.value = `新探索已建立（条件 v${data.condition_version}）`
  } catch (cause) {
    const message = cause instanceof Error ? cause.message : '创建探索失败，请重试。'
    questionNotice.value = message.includes('超时')
      ? `${message}（问题与条件已保留，可以直接重试）`
      : message
  } finally {
    stopQuestionProgress()
    busy.value = false
  }
}

function regenerateWithCurrentConditions() {
  void openQuestion(true)
}

async function submitAction(suffix: string, payload: object): Promise<boolean> {
  if (!snapshot.value || busy.value) return false
  const id = snapshot.value.id
  const generation = workspaceGeneration
  busy.value = true
  try {
    const updated = await requestSnapshot(`/api/v1/explorations/${encodeURIComponent(id)}/${suffix}`, payload)
    if (generation !== workspaceGeneration || snapshot.value?.id !== id) return false
    applySnapshot(updated)
    return true
  } catch (cause) {
    showConditionNotice(cause instanceof Error ? cause.message : '提交失败，请重试。')
    return false
  } finally {
    busy.value = false
  }
}

async function addLocalQuestion() {
  const text = conversationDraft.value.trim()
  if (!text) return
  if (fixture) localQuestions.value.push(text)
  else if (!await submitAction('messages', { text, node_id: selectedId.value || null })) return
  conversationDraft.value = ''
}

async function researchAction() {
  const data = snapshot.value
  if (!data) return
  if (taskActive.value && data.task) {
    stopConfirmOpen.value = true
  } else if (researchQuery.value.trim()) {
    stopConfirmOpen.value = false
    await submitAction('tasks', { query: researchQuery.value.trim(), base_condition_version: data.condition_version })
  }
}

async function startProactiveResearch() {
  const data = snapshot.value
  if (fixture || !data || busy.value || taskActive.value || submittingConditions.value) return
  let requestId = findProactive(data.id)
  if (!requestId) {
    const bytes = crypto.getRandomValues(new Uint8Array(16))
    requestId = Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('')
    rememberProactive(data.id, requestId)
  }
  const payload: StartProactiveResearch = {
    request_id: requestId,
    base_condition_version: data.condition_version,
    base_graph_version: data.graph_version,
  }
  const generation = workspaceGeneration
  const sameWorkspace = () => generation === workspaceGeneration && snapshot.value?.id === data.id
  busy.value = true
  try {
    const updated = await requestSnapshot(`/api/v1/explorations/${encodeURIComponent(data.id)}/tasks/proactive`, payload)
    clearProactive(data.id, requestId)
    if (sameWorkspace()) applySnapshot(updated)
  } catch (cause) {
    if (!sameWorkspace()) return
    if (cause instanceof LoadError && cause.status === 409) {
      const refreshed = await refreshSnapshot().catch(() => undefined)
      if (!sameWorkspace()) return
      if (refreshed) {
        showConditionNotice(taskActive.value ? '已有补查任务在运行。' : '已同步最新条件和地图，请确认后再发起主动补查。')
        return
      }
    } else if (cause instanceof LoadError && (cause.status === undefined || cause.status === 408 || cause.status >= 500)) {
      try {
        const checked = await checkProactive(data.id, requestId)
        if (!sameWorkspace()) return
        applySnapshot(checked.exploration)
        if (checked.accepted) return
      } catch {
        if (!sameWorkspace()) return
        scheduleRetry()
      }
    }
    showConditionNotice(cause instanceof Error ? cause.message : '提交失败，请重试。')
  } finally {
    busy.value = false
  }
}

function cancelStop() {
  stopConfirmOpen.value = false
}

async function confirmStop() {
  const data = snapshot.value
  if (!data?.task) return
  stopConfirmOpen.value = false
  await submitAction(`tasks/${encodeURIComponent(data.task.id)}/stop`, {})
}

async function refreshSnapshot() {
  const current = snapshot.value
  if (!current) return
  const request = Symbol()
  activeRefresh = request
  try {
    const data = await requestSnapshot(`/api/v1/explorations/${encodeURIComponent(current.id)}`)
    if (activeRefresh !== request || snapshot.value !== current) return
    applySnapshot(data)
    return data
  } finally {
    if (activeRefresh === request) activeRefresh = undefined
  }
}

async function askSelectedNode() {
  const node = selected.value
  const current = snapshot.value
  const message = dialogueDraft.value.trim()
  if (!node || !current || !message || dialogueSending.value) return

  const generation = workspaceGeneration
  dialogueSending.value = true
  dialogueError.value = ''
  dialogueRetryMessage.value = ''
  try {
    const reply = await askDialogue(current, { nodeId: node.id, message }, { fixture })
    if (generation !== workspaceGeneration) return
    dialogueDraft.value = ''
    if (fixture) {
      localDialogues.value = [...localDialogues.value, {
        id: `fixture-${Date.now()}`,
        created_at: new Date().toISOString(),
        request: {
          node_id: node.id,
          message,
          condition_version: current.condition_version,
          graph_version: current.graph_version,
        },
        response: reply,
      }]
    } else {
      // The server saves the turn before it answers, so re-reading keeps the
      // page and the stored history identical after a refresh.
      await refreshSnapshot()
      if (generation !== workspaceGeneration) return
    }
    if (reply.research_goal) showConditionNotice(`建议补查：${reply.research_goal}`)
    revealLatestTurn()
  } catch (cause) {
    if (generation !== workspaceGeneration) return
    if (cause instanceof DialogueConflictError) {
      const latest = await refreshSnapshot().catch(() => undefined)
      if (generation !== workspaceGeneration) return
      dialogueError.value = latest ? '上下文已更新，已重新载入探索。请确认后再次提问。' : '上下文已更新，请重新载入探索后再次提问。'
    } else if (cause instanceof DialogueUnavailableError) {
      dialogueError.value = `${cause.message}。这条提问没有保存。`
    } else if (cause instanceof DialogueRequestError && cause.status === 502) {
      // The server rejects answers whose claims are not backed by the visible
      // material. That is a content problem, not an outage: keep the question so
      // the reader can retry or rephrase.
      dialogueError.value = '回答没有通过引用校验（不是服务故障）：结论缺少材料支撑。可以换一个更具体的问法，或重试这一问。'
      dialogueDraft.value = message
      dialogueRetryMessage.value = message
    } else {
      dialogueError.value = cause instanceof Error ? cause.message : '提问失败，请重试。'
    }
  } finally {
    if (generation === workspaceGeneration) dialogueSending.value = false
  }
}

function retryDialogue() {
  dialogueDraft.value = dialogueRetryMessage.value
  void askSelectedNode()
}

function organizeByRound() {
  const nodes = snapshot.value?.nodes ?? []
  if (!nodes.length) return
  const order = new Map(nodes.map((node, index) => [node.id, index]))
  const sorted = [...nodes].sort((a, b) => {
    const layerDiff = LAYER_ORDER.indexOf(a.basis) - LAYER_ORDER.indexOf(b.basis)
    if (layerDiff) return layerDiff
    const roundDiff = (roundOf.get(a.id) ?? 0) - (roundOf.get(b.id) ?? 0)
    if (roundDiff) return roundDiff
    return (order.get(a.id) ?? 0) - (order.get(b.id) ?? 0)
  })
  const next = mobileLayout.value
    ? mobileSlots(sorted)
    : placeDesktop(sorted, new Map(), false)
  layoutY.clear()
  for (const [id, y] of next) layoutY.set(id, y)
  showConditionNotice('已按轮次整理：同一轮的观点排在一起')
}

function revealLatestTurn() {
  void nextTick(() => {
    const behavior = prefersReducedMotion() ? 'auto' : 'smooth'
    const el = detailScrollEl.value
    if (el && el.scrollHeight > el.clientHeight + 1) {
      el.scrollTo({ top: el.scrollHeight, behavior })
      return
    }
    // 窄屏没有内部滚动区，把固定底栏带回视口，避免回答把输入框顶到折叠线以下。
    dialogueFooterEl.value?.scrollIntoView({ block: 'nearest' })
  })
}

function highlightSource(sourceId: string) {
  highlightedSourceId.value = sourceId
  window.clearTimeout(highlightTimer)
  highlightTimer = window.setTimeout(() => { highlightedSourceId.value = '' }, 2600)
  void nextTick(() => {
    document.getElementById(`source-${sourceId}`)
      ?.scrollIntoView({ block: 'nearest', behavior: prefersReducedMotion() ? 'auto' : 'smooth' })
  })
}

function changeZoom(amount: number, anchor?: { x: number; y: number }) {
  applyZoom(zoom.value + amount, anchor)
}

/** Zoom while keeping the point under the cursor (or the viewport centre) fixed. */
function applyZoom(next: number, anchor?: { x: number; y: number }) {
  const value = clampZoom(next)
  if (value === zoom.value) return
  const canvas = canvasEl.value
  if (!canvas) {
    zoom.value = value
    return
  }
  const rect = canvas.getBoundingClientRect()
  const point = anchor ?? { x: rect.width / 2, y: rect.height / 2 }
  const contentX = (canvas.scrollLeft + point.x) / zoom.value
  const contentY = (canvas.scrollTop + point.y) / zoom.value
  zoom.value = value
  void nextTick(() => {
    canvas.scrollLeft = contentX * value - point.x
    canvas.scrollTop = contentY * value - point.y
  })
}

/** Fit the whole stage into the visible canvas, then centre it. */
function fitMap() {
  const canvas = canvasEl.value
  if (!canvas) return
  const baseW = canvas.clientWidth
  const baseH = canvasHeight.value
  const next = fitZoom(baseW, baseH, canvas.clientWidth, canvas.clientHeight)
  applyZoom(next)
  void nextTick(() => {
    canvas.scrollLeft = Math.max(0, (canvas.scrollWidth - canvas.clientWidth) / 2)
    canvas.scrollTop = Math.max(0, (canvas.scrollHeight - canvas.clientHeight) / 2)
  })
}

function startPan(event: PointerEvent) {
  if (event.button !== 0) return
  const target = event.target as HTMLElement
  if (target.closest('.map-node, button, a, input, textarea, .relation-hit')) return
  const canvas = canvasEl.value
  if (!canvas) return
  panOrigin = { x: event.clientX, y: event.clientY, left: canvas.scrollLeft, top: canvas.scrollTop, moved: false }
  panning.value = true
  canvas.setPointerCapture(event.pointerId)
}

function movePan(event: PointerEvent) {
  const canvas = canvasEl.value
  if (!panOrigin || !canvas) return
  const dx = event.clientX - panOrigin.x
  const dy = event.clientY - panOrigin.y
  if (!panOrigin.moved && Math.abs(dx) + Math.abs(dy) > 4) panOrigin.moved = true
  canvas.scrollLeft = panOrigin.left - dx
  canvas.scrollTop = panOrigin.top - dy
}

function endPan(event: PointerEvent) {
  const canvas = canvasEl.value
  if (panOrigin?.moved) suppressCanvasClick = true
  panOrigin = null
  panning.value = false
  if (canvas?.hasPointerCapture(event.pointerId)) canvas.releasePointerCapture(event.pointerId)
}

function handleCanvasClick() {
  if (suppressCanvasClick) {
    suppressCanvasClick = false
    return
  }
  selectedId.value = ''
}

function onCanvasWheel(event: WheelEvent) {
  if (!event.ctrlKey && !event.metaKey) return
  const canvas = canvasEl.value
  if (!canvas) return
  event.preventDefault()
  const rect = canvas.getBoundingClientRect()
  changeZoom(event.deltaY < 0 ? 0.1 : -0.1, { x: event.clientX - rect.left, y: event.clientY - rect.top })
}

function onCanvasKeydown(event: KeyboardEvent) {
  const canvas = canvasEl.value
  if (!canvas) return
  const step = event.shiftKey ? 180 : 60
  if (event.key === 'ArrowLeft') canvas.scrollLeft -= step
  else if (event.key === 'ArrowRight') canvas.scrollLeft += step
  else if (event.key === 'ArrowUp') canvas.scrollTop -= step
  else if (event.key === 'ArrowDown') canvas.scrollTop += step
  else if (event.key === '+' || event.key === '=') applyZoom(zoom.value + 0.1)
  else if (event.key === '-') applyZoom(zoom.value - 0.1)
  else if (event.key === '0') fitMap()
  else return
  event.preventDefault()
}

function toggleSelectedBranch() {
  if (!selectedHasChildren.value) return
  toggleBranch(selectedId.value)
}

function showConditionNotice(text: string) {
  conditionNotice.value = text
  window.clearTimeout(conditionNoticeTimer)
  conditionNoticeTimer = window.setTimeout(() => { conditionNotice.value = '' }, 4200)
}

async function openConditions(focusKey?: string, event?: MouseEvent) {
  if (!snapshot.value) return
  if (expandedId.value) await closeFocus(true)
  conditionBase.value = snapshot.value
  conditionDraft.value = hasSavedConditions.value
    ? { ...conditionBase.value.conditions }
    : { 学习目标: '', 适用人群: '', 使用方式: '' }
  conflictingFields.value = []
  conditionError.value = ''
  const trigger = event?.currentTarget
  conditionReturnFocus = trigger instanceof HTMLElement
    ? trigger
    : document.activeElement instanceof HTMLElement ? document.activeElement : null
  conditionSheetOpen.value = true
  document.body.style.overflow = 'hidden'
  await nextTick()
  const field = focusKey ?? (hasSavedConditions.value ? undefined : conditionKeys.value[0])
  const target = field ? document.getElementById(`condition-${field}`) : null
  if (target instanceof HTMLElement) target.focus()
  else conditionSheetEl.value?.focus({ preventScroll: true })
}

function closeConditions() {
  if (!conditionSheetOpen.value) return
  conditionSheetOpen.value = false
  document.body.style.overflow = ''
  conditionReturnFocus?.focus({ preventScroll: true })
  conditionReturnFocus = null
}

async function submitConditionsDraft() {
  const current = conditionBase.value
  if (!current || submittingConditions.value || !conditionDirty.value) return

  const emptyKey = conditionKeys.value.find(key =>
    Object.hasOwn(current.conditions, key) && !conditionDraft.value[key].trim(),
  )
  if (emptyKey) {
    conditionError.value = `「${emptyKey}」不能为空。`
    document.getElementById(`condition-${emptyKey}`)?.focus()
    return
  }
  const next = Object.fromEntries(
    Object.entries(conditionDraft.value)
      .map(([key, value]) => [key, value.trim()] as const)
      .filter(([, value]) => value),
  )

  submittingConditions.value = true
  conditionError.value = ''
  try {
    const adopted = await submitConditionChange(current, next)
    applySnapshot(adopted)
    closeConditions()
    showConditionNotice(`条件 v${adopted.condition_version} 已采用，之后的补查按新条件进行。`)
  } catch (cause) {
    if (cause instanceof ConditionConflictError) {
      const graphConflict = cause.kind === 'graph_version'
      try {
        const latest = await refreshSnapshot() ?? snapshot.value
        if (graphConflict && latest?.id === current.id && latest.condition_version === current.condition_version
          && latest.graph_version > current.graph_version) {
          conditionBase.value = latest
          conditionError.value = '地图已更新。草稿已保留，请基于最新地图重试。'
          return
        }
        if (!latest || latest.id !== current.id || latest.condition_version <= current.condition_version) {
          conditionError.value = `${graphConflict ? '地图' : '条件'}已更新，当前版本尚未载入。草稿已保留，请重试。`
          return
        }
        const edits = Object.entries(next).filter(([key, value]) => value !== current.conditions[key])
        conflictingFields.value = edits
          .filter(([key, value]) => latest.conditions[key] !== current.conditions[key] && latest.conditions[key] !== value)
          .map(([key]) => key)
        conditionBase.value = latest
        conditionDraft.value = { ...latest.conditions, ...Object.fromEntries(edits) }
        conditionError.value = '条件已在别处更新：请选择保留哪个值，其余字段已采用服务端最新值。'
      } catch {
        conditionError.value = `${graphConflict ? '地图' : '条件'}已更新，暂时无法读取最新版本。草稿已保留，请稍后重试。`
      }
    } else if (cause instanceof ConditionRequestError) {
      conditionError.value = cause.detail || `提交条件失败（HTTP ${cause.status}），请稍后重试。`
    } else {
      conditionError.value = '提交条件失败，请稍后重试。'
    }
  } finally {
    submittingConditions.value = false
  }
}

function isConflicting(key: string) {
  return conflictingFields.value.includes(key)
}

function serverConditionValue(key: string): string | undefined {
  const conditions = conditionBase.value?.conditions ?? {}
  return key in conditions ? conditions[key] : undefined
}

function adoptServerValue(key: string) {
  const value = serverConditionValue(key)
  if (value === undefined) return
  conditionDraft.value[key] = value
  conflictingFields.value = conflictingFields.value.filter(item => item !== key)
  if (!conflictingFields.value.length) conditionError.value = ''
  document.getElementById(`condition-${key}`)?.focus()
}

function updateViewportWidth() {
  viewportWidth.value = window.innerWidth
  void nextTick(() => {
    updateStageSize()
    rebuildDraggables()
  })
}

function trapTabIn(event: KeyboardEvent, root: HTMLElement | undefined) {
  if (!root) return
  const items = Array.from(root.querySelectorAll<HTMLElement>(
    'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
  )).filter(el => el.offsetWidth > 0 || el.offsetHeight > 0)
  if (!items.length) {
    event.preventDefault()
    root.focus({ preventScroll: true })
    return
  }
  const first = items[0]
  const last = items[items.length - 1]
  const active = document.activeElement as HTMLElement | null
  // Opening a dialog focuses its container; disabled controls can also retain focus.
  const onItem = active ? items.includes(active) : false
  if (event.shiftKey && (!onItem || active === first)) {
    event.preventDefault()
    last.focus()
  } else if (!event.shiftKey && (!onItem || active === last)) {
    event.preventDefault()
    first.focus()
  }
}

function onKeydown(event: KeyboardEvent) {
  if (event.key === 'Tab') {
    if (tourOpen.value) {
      trapTabIn(event, tourLayerEl.value)
      return
    }
    if (conditionSheetOpen.value) {
      trapTabIn(event, conditionSheetEl.value)
      return
    }
    if (expandedId.value) {
      trapTabIn(event, focusCardEl.value)
    }
    return
  }
  if (event.key !== 'Escape') return
  if (tourOpen.value) {
    event.preventDefault()
    closeTour('skipped')
    return
  }
  if (conditionSheetOpen.value) {
    event.preventDefault()
    if (!submittingConditions.value) closeConditions()
    return
  }
  if (expandedId.value) {
    event.preventDefault()
    void closeFocus()
  }
}

watch(selectedId, () => {
  dialogueDraft.value = ''
  dialogueError.value = ''
  highlightedSourceId.value = ''
})

watch([zoom, visibleGraphNodes], () => {
  void nextTick(rebuildDraggables)
}, { flush: 'post' })

watch(canvasHeight, () => {
  void nextTick(updateStageSize)
})

watch(snapshot, value => {
  if (value) void nextTick(maybeStartTour)
})

onMounted(() => {
  void load().finally(() => {
    // 首次进入可能还没有地图；导览也必须能在空首页和错误页打开。
    void nextTick(maybeStartTour)
  })
  window.addEventListener('resize', updateViewportWidth)
  window.addEventListener('resize', measureTour)
  window.addEventListener('keydown', onKeydown)
  window.addEventListener('online', handleOnline)
  window.addEventListener('offline', handleOffline)
  watch(stageEl, element => {
    stageObserver?.disconnect()
    stageObserver = undefined
    if (!element) return
    stageObserver = new ResizeObserver(updateStageSize)
    stageObserver.observe(element)
    updateStageSize()
  }, { immediate: true })
})

onBeforeUnmount(() => {
  window.removeEventListener('resize', updateViewportWidth)
  window.removeEventListener('resize', measureTour)
  window.removeEventListener('keydown', onKeydown)
  window.removeEventListener('online', handleOnline)
  window.removeEventListener('offline', handleOffline)
  clearRetryCountdown()
  stageObserver?.disconnect()
  for (const draggable of draggables) draggable.kill()
  draggables = []
  focusTween?.kill()
  gsap.killTweensOf('.node-shell')
  document.body.style.overflow = ''
  window.clearTimeout(copyTimer)
  window.clearTimeout(conditionNoticeTimer)
  window.clearTimeout(highlightTimer)
  window.clearInterval(taskTicker)
  taskTicker = undefined
  window.clearTimeout(bubbleTimer)
  window.clearTimeout(questionHighlightTimer)
})
</script>

<template>
  <main class="app-shell">
    <header class="topbar">
      <a class="brand" href="#workspace" aria-label="Prism 认知棱镜工作区">
        <span class="brand-icon" aria-hidden="true">
          <svg class="prism-mark" viewBox="0 0 48 48" focusable="false">
            <path d="M24 6 8 35 24 43 40 35Z" />
            <path d="M24 6v37M8 35l16-9 16 9" />
          </svg>
        </span>
        <span>Prism <small>认知棱镜</small></span>
      </a>
      <div class="topbar-actions">
        <div class="workspace-context">
          <span class="context-dot"></span>
          <span>探索工作区</span>
          <span class="context-separator">/</span>
          <span>{{ fixture ? '离线样例' : '知乎研究' }}</span>
        </div>
        <div v-if="snapshot" class="conditions-block">
          <button
            type="button"
            class="condition-summary"
            aria-haspopup="dialog"
            :aria-label="`修改目标与适用条件（当前条件 v${snapshot.condition_version}）`"
            :title="conditionValuesText"
            :disabled="busy"
            @click="openConditions(undefined, $event)"
          >
            <span class="condition-version">条件 v{{ snapshot.condition_version }}</span>
            <span class="condition-values">{{ conditionValuesText }}</span>
            <span class="condition-caret" aria-hidden="true">▾</span>
          </button>
        </div>
        <button ref="tourEntryEl" class="quiet-button tour-entry" type="button" @click="openTour()">怎么用</button>
        <button class="quiet-button" type="button" v-if="snapshot" :disabled="loading || busy || submittingConditions" @click="load()">重新载入</button>
      </div>
    </header>

    <div v-if="bubbleOpen" class="tour-bubble" role="status">
      <p>第一次来？点这里看 30 秒说明。</p>
      <div class="tour-bubble-actions">
        <button type="button" class="primary-button" @click="openTour()">看导览</button>
        <button type="button" class="quiet-button" @click="dismissBubble">知道了</button>
      </div>
    </div>

    <div v-if="!loading && (syncNotice || offline)" class="connection-banner" role="status" aria-live="polite">
      <span class="connection-dot" :class="{ 'is-offline': offline }" aria-hidden="true"></span>
      <span class="connection-text">{{ syncNotice || '网络已断开，恢复后会自动重新载入。' }}</span>
      <span v-if="lastSyncedAt" class="connection-time">上次同步 {{ lastSyncedAt.toLocaleTimeString('zh-CN', { hour12: false }) }}</span>
      <button v-if="retryingIn > 0" type="button" class="banner-action" @click="load()">立即重试（{{ retryingIn }}s）</button>
      <button v-else type="button" class="banner-action" @click="load()">重新载入</button>
    </div>

    <div v-if="leaveConfirm" class="leave-confirm" role="alertdialog" aria-labelledby="leave-confirm-text">
      <p id="leave-confirm-text">补查还在进行。开始新探索会离开当前页面，服务端的这一轮补查不会自动停止。</p>
      <div class="leave-confirm-actions">
        <a :href="locationPath" class="primary-button">还是离开</a>
        <button type="button" class="quiet-button" @click="leaveConfirm = false">留在这里</button>
      </div>
    </div>

    <section v-if="loading" class="state-screen loading-screen" aria-live="polite" aria-busy="true">
      <p class="state-eyebrow">探索工作区</p>
      <h1>正在载入探索</h1>
      <p>读取问题、观点和来源材料。</p>
      <div class="state-skeleton" aria-hidden="true">
        <span class="skeleton-line is-short"></span>
        <span class="skeleton-line"></span>
        <span class="skeleton-block"></span>
        <span class="skeleton-line is-short"></span>
      </div>
    </section>

    <section v-else-if="error" class="state-screen error-screen" role="alert">
      <p class="state-eyebrow">{{ errorKind === 'not-found' ? '找不到这次探索' : errorKind === 'offline' ? '连接中断' : '暂时无法载入' }}</p>
      <h1>{{ errorKind === 'not-found' ? '这个链接对应不了任何探索' : errorKind === 'offline' ? '网络似乎断开了' : '探索暂不可用' }}</h1>
      <p v-if="errorKind !== 'not-found'">{{ error }}</p>
      <p v-if="errorKind === 'not-found'" class="state-hint">链接可能被改动，或者这次探索已被删除。已保存的探索可以重新检索一次。</p>
      <p v-else-if="errorKind === 'offline'" class="state-hint">恢复网络后会自动重新载入，也可以现在手动重试。</p>
      <p v-else class="state-hint">服务可能在重启或暂时过载，稍后会自动按退避间隔重试。</p>
      <div class="state-actions">
        <button v-if="errorKind !== 'not-found'" class="primary-button" type="button" @click="load()">
          立即重试<span v-if="retryingIn > 0" class="retry-countdown"> · {{ retryingIn }}s 后自动重试</span>
        </button>
        <a v-if="!fixture" :class="errorKind === 'not-found' ? 'state-primary-link' : 'state-secondary-link'" :href="locationPath" @click="onLeaveClick">开始新探索</a>
        <button v-else class="quiet-button" type="button" @click="load()">重新载入样例</button>
      </div>
    </section>

    <template v-else>
      <section class="question-bar" data-tour="top" aria-label="当前探索问题">
        <div class="question-editor" :class="{ 'is-tour-target': questionHighlight }">
          <label for="question">探索问题</label>
          <form class="question-form" role="search" @submit.prevent="openQuestion()">
            <span class="question-search-icon" aria-hidden="true">
              <svg viewBox="0 0 20 20" focusable="false"><circle cx="9" cy="9" r="5.2" /><path d="m12.9 12.9 3.6 3.6" /></svg>
            </span>
            <input id="question" v-model="questionDraft" autocomplete="off" placeholder="输入一个你想弄清的问题" maxlength="2000" :disabled="busy || submittingConditions">
            <button class="question-go" type="submit" :aria-label="questionActionLabel" :title="`${questionActionLabel}（回车）`" :disabled="busy || submittingConditions || !questionDraft.trim()">
              <svg viewBox="0 0 20 20" aria-hidden="true" focusable="false"><path d="M4 10h11M10.6 5.4 15.2 10l-4.6 4.6" /></svg>
            </button>
          </form>
          <p v-if="!busy" class="question-entry-hint">
            输入问题后按 <kbd>回车</kbd> 开始<span v-if="fixture">；离线样例不会真的检索</span>
          </p>
          <p v-if="busy && questionStage" class="question-progress" role="status">
            {{ questionStage }} <span>已用 {{ questionElapsed }}s · 阶段为估算</span>
          </p>
          <div v-if="regenOpen" class="regen-notice" role="status">
            <p>这已经是当前探索。要按现在的条件重新生成，还是继续看当前地图？</p>
            <div class="regen-actions">
              <button type="button" class="primary-button" @click="regenerateWithCurrentConditions">按当前条件重新生成</button>
              <button type="button" class="quiet-button" @click="regenOpen = false">继续看当前地图</button>
            </div>
          </div>
          <p v-if="questionNotice" class="question-notice" role="status">{{ questionNotice }}</p>
        </div>
      </section>

      <section v-if="!snapshot" class="empty-start" aria-labelledby="empty-title">
        <p class="empty-eyebrow">第一次探索</p>
        <h1 id="empty-title">从一个真问题开始</h1>
        <p class="empty-lead">输入后，Prism 会检索知乎材料、抽取观点、生成一张可追溯的认知地图。通常需要 15–40 秒。</p>
        <div class="empty-examples" aria-label="可以试的问题">
          <p>不知道问什么，可以先试这些：</p>
          <button v-for="q in starterQuestions" :key="q" type="button" class="empty-example" :disabled="busy || submittingConditions" @click="startFromExample(q)">{{ q }}</button>
        </div>
        <p class="empty-note">前提：服务端已配置知乎检索与模型密钥。失败时页面会显示具体原因。</p>
      </section>

      <template v-if="snapshot">
      <section id="workspace" class="workspace-grid" aria-label="观点探索工作区">
        <section class="map-panel" data-tour="map" aria-labelledby="map-title">
          <header class="panel-heading map-heading">
            <div>
              <h1 id="map-title">认知地图</h1>
            </div>
            <div class="map-tools" aria-label="地图操作">
              <button type="button" aria-label="缩小地图" title="缩小地图（Ctrl/⌘ + 滚轮）" :disabled="zoom <= 0.35" @click="changeZoom(-0.1)">
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12" /></svg>
              </button>
              <output class="zoom-level" aria-live="polite">{{ Math.round(zoom * 100) }}%</output>
              <button type="button" aria-label="放大地图" title="放大地图" :disabled="zoom >= 1.6" @click="changeZoom(0.1)">
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 10h12M10 4v12" /></svg>
              </button>
              <button type="button" aria-label="重置缩放" title="重置缩放" :disabled="zoom === 1" @click="zoom = 1">
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4.5 8A6 6 0 1 1 4 11M4.5 4.5V8H8" /></svg>
              </button>
              <button type="button" aria-label="适配全部节点" title="适配全部节点（0）" @click="fitMap">
                <svg viewBox="0 0 20 20" aria-hidden="true"><path d="M4 8V4h4M12 4h4v4M16 12v4h-4M8 16H4v-4" /></svg>
              </button>
              <button type="button" aria-label="复位卡片位置" title="复位卡片位置" :disabled="!hasOffsets" @click="resetPositions">
                <svg viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="3.2" /><path d="M10 2.5v3M10 14.5v3M2.5 10h3M14.5 10h3" /></svg>
              </button>
              <button v-if="hasRounds" class="round-tool" type="button" aria-label="按轮次整理卡片" title="按轮次整理卡片" @click="organizeByRound">按轮次</button>
              <button class="branch-toggle" type="button" :disabled="!selectedHasChildren"
                :aria-pressed="selectedBranchCollapsed"
                :aria-label="selectedBranchCollapsed ? '展开选中节点的分支' : '收起选中节点的分支'"
                :title="selectedBranchCollapsed ? '展开选中节点的分支' : '收起选中节点的分支'"
                @click="toggleSelectedBranch">
                <svg viewBox="0 0 20 20" aria-hidden="true">
                  <path :d="selectedBranchCollapsed ? 'm5 11 5-5 5 5' : 'm5 7 5 5 5-5'" />
                </svg>
              </button>
            </div>
            <div class="map-count">
              <strong>{{ visibleGraphNodes.length }}</strong>
              <span v-if="hiddenNodeIds.size">/ {{ snapshot.nodes.length }}</span><span>个节点</span><i></i>
              <strong>{{ visibleGraphEdges.length }}</strong>
              <span v-if="hiddenNodeIds.size">/ {{ snapshot.edges.length }}</span><span>条关系</span>
              <span v-if="hiddenNodeIds.size" class="fold-summary">已折叠 {{ hiddenNodeIds.size }}</span>
            </div>
          </header>

          <div class="map-legend" aria-label="节点图例">
            <span><i class="legend-mark source-mark"></i>来源观点</span>
            <span><i class="legend-mark inference-mark"></i>AI 推断</span>
            <span><i class="legend-mark question-mark"></i>研究问题</span>
          </div>
          <div class="relation-legend" aria-label="关系图例">
            <span v-for="kind in relationKinds" :key="kind" :class="`line-${kind}`"><i></i>{{ relationLabels[kind] }}</span>
          </div>

          <div v-if="deltaNote" class="delta-strip" role="status" aria-live="polite">
            <span class="delta-badge">新增</span>
            <span>{{ deltaNote }}</span>
            <span v-if="deltaReason" class="delta-reason">{{ deltaReason }}</span>
            <button type="button" class="delta-dismiss" aria-label="关闭增量提示" @click="clearDelta">×</button>
          </div>
          <button v-if="expandedLayers.size" type="button" class="layer-reset" @click="expandedLayers = new Set()">
            收起长列
          </button>

          <div v-if="!snapshot.nodes.length" class="map-empty" role="status">
            <p class="map-empty-eyebrow">空结果</p>
            <h2>这次探索还没有观点</h2>
            <p>检索没有返回可用材料，或者建图时没有抽出观点。可以重新载入，或者换一个更具体的问题。</p>
            <div class="map-empty-actions">
              <button type="button" class="primary-button" @click="load()">重新载入</button>
              <a v-if="!fixture" :href="locationPath">换一个问题</a>
            </div>
          </div>

          <div
            v-else
            ref="canvasEl"
            class="map-canvas"
            :class="{ 'is-panning': panning }"
            tabindex="0"
            aria-label="可缩放、可拖动和展开的分层观点关系图。方向键平移，0 适配，加减号缩放。"
            @pointerdown="startPan"
            @pointermove="movePan"
            @pointerup="endPan"
            @pointercancel="endPan"
            @wheel="onCanvasWheel"
            @keydown="onCanvasKeydown"
          >
            <div ref="stageEl" class="map-stage" :style="{ zoom, height: `${canvasHeight}px` }" @click.self="handleCanvasClick">
              <svg class="relations" :viewBox="`0 0 ${stageSize.w} ${stageSize.h}`" preserveAspectRatio="none" aria-hidden="true">
                <defs>
                  <marker
                    v-for="kind in relationKinds"
                    :id="`relation-arrow-${kind}`"
                    :key="kind"
                    viewBox="0 0 8 8"
                    refX="7.2"
                    refY="4"
                    markerWidth="7"
                    markerHeight="7"
                    orient="auto-start-reverse"
                    markerUnits="userSpaceOnUse"
                  >
                    <path d="M0.5 0.8 7.4 4 0.5 7.2Z" :fill="relationColors[kind]" />
                  </marker>
                </defs>
                <path
                  v-for="item in visibleGraphEdges"
                  :key="item.edge.id"
                  :d="edgePath(item)"
                  :marker-end="`url(#relation-arrow-${item.edge.kind})`"
                  :class="['relation-line', `relation-${item.edge.kind}`, { active: item.edge.origin === selectedId || item.edge.target === selectedId, 'is-new': recentEdgeSet.has(item.edge.id) }]"
                />
                <path
                  v-for="item in visibleGraphEdges"
                  :key="`hit-${item.edge.id}`"
                  :d="edgePath(item)"
                  class="relation-hit"
                  :class="{ active: activeEdgeId === item.edge.id }"
                  tabindex="0"
                  role="button"
                  :aria-label="`关系：${relationLabels[item.edge.kind]}，${nodeById.get(item.edge.origin)?.text ?? ''} → ${nodeById.get(item.edge.target)?.text ?? ''}`"
                  @click.stop="selectEdge(item.edge.id)"
                  @keydown.enter.prevent="selectEdge(item.edge.id)"
                  @keydown.space.prevent="selectEdge(item.edge.id)"
                />
              </svg>

              <div
                v-for="{ node, position } in visibleGraphNodes"
                :key="node.id"
                :ref="element => setShellEl(node.id, element)"
                class="node-shell"
                :class="{ selected: selectedId === node.id, expanded: expandedId === node.id, 'is-new': recentNodeSet.has(node.id), 'is-edge-active': activeEdgeNodeIds.has(node.id) }"
                :style="{ left: `${position.x}%`, top: `${position.y}px` }"
              >
                <button
                  type="button"
                  class="map-node"
                  :class="[`node-${node.basis}`, { selected: selectedId === node.id, 'needs-review': node.needs_review, collapsed: collapsedIds.has(node.id) }]"
                  :aria-pressed="selectedId === node.id"
                  :aria-label="`选择观点：${node.text}`"
                  @click="selectNode(node.id)"
                  @dblclick="openFocus(node.id)"
                >
                  <span class="node-grip node-layer" aria-hidden="true" title="拖动卡片重新排布"><i></i><i></i><i></i></span>
                  <span class="node-content">
                    <span class="node-kind"><span v-if="roundOf.get(node.id)" class="node-round">第{{ roundOf.get(node.id) }}轮</span>{{ nodeLabels[node.basis] }} · {{ kindLabels[node.kind] }}<template v-if="node.needs_review"> · 待复查</template></span>
                    <span class="node-text">{{ node.text }}</span>
                  </span>
                </button>
                <span v-if="recentNodeSet.has(node.id)" class="node-new" aria-hidden="true">新</span>

                <button
                  v-if="hiddenCount(node.id)"
                  type="button"
                  class="node-fold"
                  :aria-label="`展开 ${hiddenCount(node.id)} 个被折叠的节点`"
                  @click.stop="toggleBranch(node.id)"
                >+{{ hiddenCount(node.id) }}</button>

                <button
                  type="button"
                  class="node-expand"
                  :aria-expanded="expandedId === node.id"
                  :aria-label="`展开「${node.text}」的详情`"
                  title="展开详情"
                  @click.stop="openFocus(node.id)"
                >展开</button>
              </div>

              <span v-if="!visibleGraphNodes.length" class="empty-map">当前探索还没有观点节点。</span>
            </div>
          </div>
          <div v-if="layerOverflow.length" class="layer-fold-bar">
            <button
              v-for="row in layerOverflow"
              :key="`more-${row.basis}`"
              type="button"
              class="layer-more"
              @click="expandedLayers = new Set([...expandedLayers, row.basis])"
            >{{ nodeLabels[row.basis] }}还有 {{ row.hidden }} 张 · 展开</button>
          </div>
          <footer class="map-caption">
            <span v-if="activeEdge" class="edge-caption">
              <i class="facet-caption"><b></b><b></b><b></b></i>
              关系：{{ relationLabels[activeEdge.kind] }} · {{ nodeById.get(activeEdge.origin)?.text ?? '' }} → {{ nodeById.get(activeEdge.target)?.text ?? '' }}
            </span>
            <span v-else><i class="facet-caption"><b></b><b></b><b></b></i>观点、来源与推断分层呈现</span>
            <span>{{ fixture ? '样例数据 · 非真实检索结果' : '知乎搜索 · ' + snapshot.sources.length + ' 条材料' }}</span>
          </footer>
        </section>

        <aside v-if="selected" class="detail-panel" data-tour="detail" aria-live="polite">
          <div ref="detailScrollEl" class="detail-scroll">
          <header class="panel-heading detail-heading">
            <div>
              <h2>观点依据</h2>
              <p class="detail-sub">{{ nodeLabels[selected.basis] }} · {{ kindLabels[selected.kind] }}</p>
            </div>
            <span class="node-index">{{ sources.length }} 条引用</span>
          </header>

          <div class="detail-layer" :class="`detail-${selected.basis}`">
            <span class="detail-type">{{ nodeLabels[selected.basis] }}</span>
            <h3>{{ selected.text }}</h3>
            <p v-if="selected.needs_review" class="review-note"><span></span>当前条件下需要复查</p>
          </div>

          <section v-if="provenance" class="provenance" :class="`provenance-${provenance.tone}`" aria-label="这条观点的来源性质">
            <p class="provenance-title">{{ provenance.title }}</p>
            <p class="provenance-body">{{ provenance.body }}</p>
          </section>

          <section class="source-section" aria-labelledby="source-title">
            <div class="source-heading">
              <h3 id="source-title">引用材料</h3>
              <span>{{ sources.length }} 条</span>
            </div>

            <SourceCard
              v-for="(source, index) in sources"
              :id="`source-${source.id}`"
              :key="source.id"
              :source="source"
              :index="index"
              :class="{ 'is-highlighted': highlightedSourceId === source.id, 'is-new': recentSourceSet.has(source.id) }"
              @copy="copySourceLink"
            />

            <p v-if="!sources.length" class="no-source">这个节点目前没有引用材料。它可能是研究问题，也可能是待核实的推断。</p>
          </section>

          <div class="evidence-key">
            <span class="key-facets"><i></i><i></i><i></i></span>
            <p><strong>来源概括</strong>来自材料；<strong>AI 推断</strong>仍需依据核验。</p>
          </div>

          <section class="dialogue-section" aria-labelledby="dialogue-title">
            <div class="dialogue-heading">
              <h3 id="dialogue-title">问这条</h3>
              <span v-if="nodeDialogues.length">{{ nodeDialogues.length }} 轮</span>
            </div>

            <div v-if="nodeDialogues.length" class="dialogue-history" aria-live="polite">
              <article v-for="turn in nodeDialogues" :key="turn.id" class="dialogue-turn">
                <p class="dialogue-question">{{ turn.request.message }}</p>
                <p class="dialogue-reply">{{ turn.response.reply }}</p>
                <p class="dialogue-meta">
                  <span class="dialogue-intent" :class="`intent-${turn.response.intent}`">{{ intentLabels[turn.response.intent] }}</span>
                  <span v-if="turn.response.citations.length">{{ turn.response.citations.length }} 条引用</span>
                  <span v-if="turn.request.condition_version !== snapshot.condition_version">按条件 v{{ turn.request.condition_version }} 回答</span>
                </p>
                <div v-if="turn.response.citations.length" class="dialogue-citations">
                  <button
                    v-for="citation in turn.response.citations"
                    :key="citation.source_id"
                    type="button"
                    class="dialogue-citation"
                    :aria-label="`查看引用来源：${sourceTitle(citation.source_id)}`"
                    @click="highlightSource(citation.source_id)"
                  >
                    <span class="citation-source">{{ sourceTitle(citation.source_id) }}</span>
                    <span class="citation-quote">「{{ citation.quote }}」</span>
                  </button>
                </div>
                <p v-if="turn.response.research_goal" class="dialogue-goal">
                  建议补查：{{ turn.response.research_goal }}
                  <button type="button" class="dialogue-goal-button" disabled title="补查任务由研究任务面板发起">待补查接口</button>
                </p>
              </article>
            </div>
          </section>
          </div>

          <div ref="dialogueFooterEl" class="dialogue-footer">
            <form class="dialogue-form" @submit.prevent="askSelectedNode">
              <input
                v-model="dialogueDraft"
                :aria-label="`就「${selected?.text ?? ''}」继续提问`"
                placeholder="例如：这条材料能说明什么？"
                maxlength="4000"
                :disabled="dialogueSending"
              >
              <button type="submit" :disabled="dialogueSending || !dialogueDraft.trim()">{{ dialogueSending ? '回答中…' : '问这条' }}</button>
            </form>
            <p v-if="dialogueSending" class="dialogue-status" role="status">Prism 正在读当前条件和材料…</p>
            <p v-if="dialogueError" class="dialogue-error" role="alert">
              {{ dialogueError }}
              <button v-if="dialogueRetryMessage" type="button" class="dialogue-retry" @click="retryDialogue">用原问题重试</button>
            </p>
            <p class="dialogue-hint">{{ fixture ? '离线模拟回答，只复用样例材料；真实回答需要 B04 对话引擎。' : '回答会引用这条观点的材料，不会改写地图；补查请用右侧任务面板。' }}</p>
          </div>
        </aside>

        <aside v-else class="detail-panel empty-detail">
          <h2>选择一个观点</h2>
          <p>查看它的来源、作者和原文摘录。</p>
        </aside>
      </section>

      <section v-if="snapshot && nextStepCards.length" class="next-steps" aria-labelledby="next-steps-title">
        <div class="next-steps-heading">
          <h2 id="next-steps-title">下一步</h2>
        </div>
        <div class="next-steps-rail">
          <NextStepCard
            v-for="card in nextStepCards"
            :key="card.id"
            :card="card"
            @action="useCardAction"
            @dismiss="dismissNextStep"
          />
        </div>
      </section>

      <section class="bottom-rail" aria-label="对话与研究任务">
        <div class="conversation-panel">
          <div class="bottom-title">
            <strong>加入待查清单</strong>
            <span class="panel-sub">只记录问题，不发起检索</span>
          </div>
          <div class="conversation-content">
            <div v-if="questionList.length" class="local-messages" :class="{ 'is-expanded': showAllQuestions }" aria-live="polite">
              <p v-for="(message, index) in visibleQuestions" :key="`${index}-${message}`">{{ message }}</p>
              <button v-if="questionList.length > 2" type="button" class="local-messages-toggle" @click="showAllQuestions = !showAllQuestions">
                {{ showAllQuestions ? '收起清单' : `展开全部 ${questionList.length} 条` }}
              </button>
            </div>
            <form class="conversation-form" @submit.prevent="addLocalQuestion">
              <input v-model="conversationDraft" aria-label="加入待查清单的问题" placeholder="例如：为什么这个前提需要复查？">
              <button class="send-button" type="submit" :disabled="busy || !conversationDraft.trim()">加入清单</button>
            </form>
            <span class="local-note">{{ fixture ? '问题仅保存在当前页面。' : '会随探索保存；要真正检索，请到右侧「研究任务」发起补查。' }}</span>
          </div>
        </div>

        <aside class="task-panel" data-tour="research" aria-label="研究任务">
          <div class="bottom-title">
            <strong>发起补查</strong>
            <span class="task-query">{{ snapshot.task?.query ?? '暂无进行中的研究' }}</span>
          </div>

          <template v-if="snapshot.task">
            <div class="task-state" role="status" aria-live="polite">
              <span class="task-indicator" :class="`task-${snapshot.task.status}`"></span>
              <span>{{ statusLabels[snapshot.task.status] }}</span>
              <span v-if="snapshot.task.trigger === 'proactive'" class="task-version">主动补查</span>
              <span v-if="taskActive" class="task-elapsed">已运行 {{ elapsedLabel }}</span>
              <span class="task-version">条件 v{{ snapshot.task.condition_version }}</span>
            </div>

            <div v-if="taskActive" class="task-progress">
              <div class="task-progress-head">
                <span>{{ taskPhaseLabel || '研究进行中' }}</span>
                <span v-if="taskHasProgress">{{ taskProgressPercent }}%</span>
              </div>
              <div
                class="task-bar"
                :class="{ 'is-indeterminate': !taskHasProgress }"
                role="progressbar"
                aria-label="补查进度"
                :aria-valuemin="0"
                :aria-valuemax="100"
                :aria-valuenow="taskHasProgress ? taskProgressPercent : undefined"
              ><i :style="taskHasProgress ? { width: `${taskProgressPercent}%` } : undefined"></i></div>
              <p class="task-progress-text">{{ snapshot.task.detail ?? '已提交，等待服务端返回进展…' }}</p>
              <p class="task-hint">{{ fixture ? '离线样例不会自动推进；下面的按钮会演示一轮完整流转。' : taskHasProgress ? '阶段与百分比由服务端任务状态返回。' : '等待服务端返回任务阶段…' }}</p>
            </div>

            <div v-else-if="snapshot.task.status === 'completed'" class="task-result">
              <p class="task-result-main">
                <template v-if="taskResultTotal">本轮补查：<b>+{{ taskCompletedResult?.nodes }}</b> 观点 · <b>+{{ taskCompletedResult?.edges }}</b> 关系 · <b>+{{ taskCompletedResult?.sources }}</b> 材料</template>
                <template v-else-if="taskResultSummary">{{ taskResultSummary }}</template>
                <template v-else>这次补查没有新增内容</template>
              </p>
              <p v-if="taskHasRecentDelta" class="task-hint">新增部分在图上标了「新」，20 秒后淡出。</p>
              <p v-else-if="!taskResultTotal && !taskResultSummary" class="task-hint">换个问法，或先调整条件再试。</p>
              <details v-if="taskFinishReason || taskReviewReasons.length" class="task-review">
                <summary>{{ taskFinishReason ? '查看补查详情' : `查看 ${taskReviewReasons.length} 条待复查说明` }}</summary>
                <p v-if="taskFinishReason">{{ taskFinishReason }}</p>
                <ul v-if="taskReviewReasons.length">
                  <li v-for="(reason, index) in taskReviewReasons" :key="index">{{ reason }}</li>
                </ul>
              </details>
            </div>

            <div v-else-if="snapshot.task.status === 'cancelled'" class="task-result">
              <p class="task-result-main">已停止，本轮没有写入新内容。</p>
              <p class="task-hint">{{ snapshot.task.detail ?? '需要时可以直接重新发起补查。' }}</p>
            </div>

            <div v-else-if="snapshot.task.status === 'failed'" class="task-failure" role="alert">
              <p class="task-failure-title">{{ taskFailure?.title }}</p>
              <p class="task-hint">{{ taskFailure?.hint }}</p>
              <button class="task-retry" type="button" @click="retryResearch">按同样的问题重试</button>
            </div>
          </template>
          <p v-else class="task-hint">还没有发起补查。补查会检索新材料并改写地图；输入一个问题开始，或先从右侧「问这条」里问出「需补查」。</p>

          <div v-if="stopConfirmOpen" class="task-confirm" role="group" aria-label="确认停止补查">
            <p>停止后这一轮的结果不会写入地图。</p>
            <div class="task-confirm-actions">
              <button type="button" @click="confirmStop">停止</button>
              <button type="button" @click="cancelStop">继续等待</button>
            </div>
          </div>

          <button v-if="fixture" class="sim-research" type="button" :disabled="simBusy || busy" @click="simulateResearch">
            {{ simBusy ? '模拟补查中…' : '离线模拟一次补查' }}
          </button>
          <p v-if="fixture" class="sim-note">演示状态流转与增量高亮，不调用真实检索。</p>
          <form v-if="!fixture" class="conversation-form" @submit.prevent="researchAction">
            <input v-model="researchQuery" aria-label="补查问题" :placeholder="taskActive ? '补查进行中…' : '输入要补查的问题'" :disabled="busy || taskActive">
            <button type="submit" :disabled="busy || (!taskActive && !researchQuery.trim())">{{ taskActive ? '停止补查' : '发起补查' }}</button>
          </form>
          <p v-if="!fixture" class="task-form-note">发起补查会检索新材料并改写地图，不只是问答。</p>
          <div v-if="!fixture" class="task-proactive">
            <button
              class="task-retry"
              type="button"
              :disabled="busy || taskActive || submittingConditions"
              @click="startProactiveResearch"
            >主动补查一次</button>
            <p class="task-form-note">按当前条件选择一个研究目标，检索并补充地图。</p>
          </div>
        </aside>
      </section>

      </template>
      <div v-if="copyNotice" class="copy-toast" role="status">{{ copyNotice }}</div>
      <div v-if="conditionNotice" class="condition-toast" role="status">{{ conditionNotice }}</div>
    </template>
    <Teleport to="body">
      <div v-if="expandedNode" class="node-focus-layer" @click.self="closeFocus()">
        <article
          ref="focusCardEl"
          class="node-focus-card"
          :class="`focus-${expandedNode.basis}`"
          role="dialog"
          aria-modal="true"
          :aria-label="`观点详情：${expandedNode.text}`"
          tabindex="-1"
        >
          <header class="focus-head">
            <span class="focus-kind">{{ nodeLabels[expandedNode.basis] }} · {{ kindLabels[expandedNode.kind] }}</span>
            <button type="button" class="focus-close" aria-label="收起详情" @click="closeFocus()">×</button>
          </header>
          <h2>{{ expandedNode.text }}</h2>
          <p v-if="expandedNode.needs_review" class="focus-review">当前条件下需要复查</p>
          <p v-if="focusProvenance" class="focus-provenance">{{ focusProvenance.title }}</p>

          <section v-if="focusRelations.length" class="focus-section" aria-labelledby="focus-relations">
            <h3 id="focus-relations">关系 <span>{{ focusRelations.length }}</span></h3>
            <ul class="focus-relation-list">
              <li v-for="relation in focusRelations" :key="relation.id">
                <span class="focus-direction" aria-hidden="true">{{ relation.direction === 'out' ? '→' : '←' }}</span>
                <span class="focus-relation-kind" :class="`kind-${relation.kind}`">{{ relation.direction === 'out' ? relationLabels[relation.kind] : `被${relationLabels[relation.kind]}` }}</span>
                <span class="focus-relation-text">{{ relation.text }}</span>
              </li>
            </ul>
          </section>

          <section v-if="focusSources.length" class="focus-section" aria-labelledby="focus-sources">
            <h3 id="focus-sources">引用材料 <span>{{ focusSources.length }}</span></h3>
            <SourceCard
              v-for="(source, index) in focusSources"
              :key="source.id"
              :source="source"
              :index="index"
              @copy="copySourceLink"
            />
          </section>

          <p v-if="!focusSources.length && !focusRelations.length" class="focus-empty">这个节点还没有引用材料，也没有已记录的关系。</p>
          <footer class="focus-foot">拖动地图卡片可重新排布，关系边会跟随；按 Esc 收起。</footer>
        </article>
      </div>
    </Teleport>

    <Teleport to="body">
      <div v-if="conditionSheetOpen && snapshot" class="condition-layer" @click.self="!submittingConditions && closeConditions()">
        <section
          ref="conditionSheetEl"
          class="condition-sheet"
          role="dialog"
          aria-modal="true"
          aria-labelledby="condition-title"
          tabindex="-1"
        >
          <header class="condition-head">
            <div>
              <p class="condition-eyebrow">目标与适用条件</p>
              <h2 id="condition-title">换一组条件，再看这条路</h2>
            </div>
            <button type="button" class="condition-close" aria-label="关闭条件面板" :disabled="submittingConditions" @click="closeConditions()">×</button>
          </header>

          <p class="condition-hint">条件决定材料范围与复查标准；改完提交后，结论会按新条件重新审视。</p>

          <p class="condition-goal">
            <span>当前目标</span>
            <strong>{{ snapshot.question }}</strong>
            <em>目标决定材料范围；换问题会开始一次新的探索，不在这里改。</em>
          </p>

          <form class="condition-form" @submit.prevent="submitConditionsDraft">
            <div v-for="key in conditionKeys" :key="key" class="condition-field">
              <div class="condition-label-row">
                <label :for="`condition-${key}`">{{ key }}</label>
                <span v-if="isConflicting(key)" class="condition-flag">已冲突</span>
              </div>
              <input
                :id="`condition-${key}`"
                v-model="conditionDraft[key]"
                type="text"
                maxlength="40"
                autocomplete="off"
                :disabled="submittingConditions"
                :aria-invalid="isConflicting(key)"
                :aria-describedby="isConflicting(key) ? `conflict-${key}` : undefined"
              >
              <div v-if="isConflicting(key)" :id="`conflict-${key}`" class="condition-conflict">
                <p class="condition-conflict-line">
                  <span>你准备提交：</span>
                  <strong>{{ conditionDraft[key] }}</strong>
                </p>
                <p v-if="serverConditionValue(key) !== undefined" class="condition-conflict-line">
                  <span>服务端当前值：</span>
                  <strong>{{ serverConditionValue(key) }}</strong>
                  <button type="button" class="condition-adopt" @click="adoptServerValue(key)">采用服务端值</button>
                </p>
                <p v-else class="condition-conflict-line">
                  <span>服务端已删除此字段，提交会重新加上。</span>
                </p>
              </div>
              <div v-if="conditionOptions[key]?.length" class="condition-suggestions" role="group" :aria-label="`${key}的常见选项`">
                <button
                  v-for="option in conditionOptions[key]"
                  :key="option"
                  type="button"
                  class="condition-suggestion"
                  :class="{ active: conditionDraft[key] === option, 'is-server': isConflicting(key) && serverConditionValue(key) === option }"
                  :aria-pressed="conditionDraft[key] === option"
                  :disabled="submittingConditions"
                  @click="conditionDraft[key] = option"
                >{{ option }}</button>
              </div>
            </div>

            <p class="condition-hint">
              {{ hasSavedConditions
                ? '可以直接输入，也可以从常见选项里挑。提交后以服务端采用的条件版本为准。'
                : '任选一项填写，留空的条件不会提交。' }}
            </p>
            <p v-if="conditionError" class="condition-error" role="alert">{{ conditionError }}</p>

            <footer class="condition-foot">
              <span class="condition-adopted">当前采用 条件 v{{ snapshot.condition_version }}</span>
              <button type="button" class="condition-cancel" :disabled="submittingConditions" @click="closeConditions()">取消</button>
              <button type="submit" class="condition-submit" :disabled="!conditionDirty || submittingConditions">
                {{ submittingConditions ? '提交中…' : conditionDirty ? '提交条件' : '条件未变化' }}
              </button>
            </footer>
          </form>
        </section>
      </div>
    </Teleport>
    <div v-if="tourOpen" ref="tourLayerEl" class="tour-wrap">
      <TourCard
        :step="tourStep"
        :index="tourIndex"
        :total="tourTotal"
        :rect="tourRect"
        :placement="tourPlacement"
        @prev="prevTour"
        @next="nextTour"
        @jump="jumpTour"
        @close="closeTour()"
      />
    </div>
  </main>
</template>

<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=DM+Sans:wght@400;500;600;700&family=Source+Sans+3:wght@400;500;600;700&display=swap');

:root {
  font-family: 'Source Sans 3', 'Microsoft YaHei', sans-serif;
  color: #1d2c28;
  background: #edf1eb;
  font-synthesis: none;
  text-rendering: optimizeLegibility;
  --ground: #edf1eb;
  --surface: #f8faf6;
  --paper: #ffffff;
  --ink: #1d2c28;
  --muted: #63756c;
  --line: #d0d9d2;
  --source: #267666;
  --inference: #cb684e;
  --question: #7f91c4;
  --condition: #ad7840;
}

* { box-sizing: border-box; }
body { margin: 0; min-width: 320px; min-height: 100svh; }
button, input { font: inherit; }
button { color: inherit; }
button:focus-visible, input:focus-visible, a:focus-visible { outline: 3px solid #287d6e; outline-offset: 3px; }
::selection { color: #10231f; background: #b8ded2; }

.app-shell {
  width: min(100%, 1680px);
  min-height: 100svh;
  margin: 0 auto;
  padding: 0 28px 24px;
  display: flex;
  flex-direction: column;
}

.topbar {
  min-height: 64px;
  display: flex;
  align-items: center;
  justify-content: space-between;
  border-bottom: 1px solid var(--line); /* taste-skill-ignore: one shell boundary for the app workspace */
}

.brand {
  display: inline-flex;
  gap: 11px;
  align-items: center;
  color: var(--ink);
  text-decoration: none;
  font-family: 'DM Sans', sans-serif;
  font-size: 16px;
  font-weight: 700;
}

.brand small { margin-left: 5px; color: #56685f; font-size: 13px; font-weight: 500; }
.prism-mark { width: 40px; height: 34px; flex: none; display: block; overflow: visible; }
.prism-mark path { fill: none; stroke-width: 1.45; stroke-linecap: round; stroke-linejoin: round; }
.prism-back { fill: #1a2622; stroke: #8eaaa0; }
.prism-front { fill: #202c28; stroke: var(--source); }
.prism-edge { fill: none; stroke: #8eaaa0; }
.prism-inner-ray { stroke: #d1ff45; stroke-width: 1.5; }
.prism-ray { stroke-width: 1.8; }
.prism-ray-source { stroke: var(--source); }
.prism-ray-inference { stroke: var(--inference); }
.prism-ray-question { stroke: var(--question); }
.workspace-context { display: flex; align-items: center; gap: 9px; color: #52675d; font-size: 13px; }
.topbar-actions { display: flex; align-items: center; gap: 6px; margin-left: auto; }
.context-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--source); }
.context-separator { color: #9aa79f; }
.quiet-button { padding: 7px 10px; background: transparent; border: 1px solid transparent; border-radius: 4px; color: #53685e; cursor: pointer; }
.quiet-button:hover:not(:disabled) { background: #e2eae2; border-color: #c8d2ca; }
.quiet-button:disabled { opacity: .55; cursor: wait; }

.question-bar { padding: 18px 0 17px; display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; }
.question-editor { flex: 1; min-width: 260px; }
.question-editor > label { display: block; color: #53665c; font-size: 12px; line-height: 1.3; }
.question-form { display: flex; align-items: center; gap: 10px; margin-top: 6px; }
.question-form input { flex: 1; width: auto; min-width: 0; padding: 0; border: 0; background: transparent; color: var(--ink); font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 22px; font-weight: 600; }
.question-form input:focus-visible { outline: none; border-bottom: 2px solid var(--source); }
.primary-button { flex: none; padding: 8px 13px; border: 1px solid #1d4b40; border-radius: 4px; background: #1d4b40; color: white; font-size: 13px; cursor: pointer; }
.primary-button:hover { background: #153d34; }
.question-notice { margin: 5px 0 0; color: #9d583d; font-size: 12px; }
.conditions { display: flex; flex-wrap: wrap; gap: 8px; justify-content: flex-end; }
.conditions-block { display: flex; flex-direction: column; align-items: flex-end; gap: 7px; }
.conditions-intro { margin: 0; display: flex; align-items: center; gap: 6px; font-size: 11px; line-height: 1.4; color: #7c877f; }
.intro-dot { width: 5px; height: 5px; flex: none; border-radius: 50%; background: var(--source); }
@media (max-width: 700px) {
  .conditions-block { width: 100%; align-items: stretch; }
  .conditions-intro { justify-content: flex-start; }
}
.condition { display: grid; gap: 1px; min-width: 124px; padding: 7px 11px 8px; border: 1px solid #c7d1c9; border-radius: 4px; background: #f5f8f2; }
.condition span { color: #53665c; font-size: 12px; }
.condition strong { color: #354a40; font-size: 13px; font-weight: 600; }

.workspace-grid { flex: 1; min-height: 420px; display: grid; grid-template-columns: minmax(0, 1fr) 318px; gap: 14px; }
.map-panel, .detail-panel { min-width: 0; border: 1px solid var(--line); background: var(--surface); }
.map-panel { min-height: 420px; display: flex; flex-direction: column; }
.panel-heading { display: flex; align-items: center; justify-content: space-between; }
.map-heading { min-height: 68px; padding: 12px 20px 8px; }
.map-heading h1, .detail-heading h2 { margin: 3px 0 0; font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 17px; line-height: 1.25; font-weight: 600; }
.map-count { display: flex; align-items: baseline; gap: 5px; color: #53665c; font-size: 12px; }
.map-count strong { color: #30483d; font-family: 'DM Sans', sans-serif; font-size: 14px; font-weight: 600; font-variant-numeric: tabular-nums; }
.map-count i { width: 1px; height: 12px; margin: 0 5px; background: #c6d0c8; }
.map-legend { display: flex; flex-wrap: wrap; gap: 18px; padding: 0 20px 10px; color: #53665c; font-size: 12px; }
.map-legend span { display: inline-flex; align-items: center; gap: 6px; }
.legend-mark { width: 8px; height: 8px; display: inline-block; border: 1px solid currentColor; transform: rotate(45deg); }
.source-mark { color: var(--source); background: #d8eae3; }
.inference-mark { color: var(--inference); background: #f2dfd8; }
.question-mark { color: var(--question); background: #e3e7f2; }

.map-canvas { position: relative; flex: 1; min-height: 330px; margin: 0 8px; overflow: hidden; }
.map-canvas::before, .map-canvas::after { content: ''; position: absolute; pointer-events: none; border: 1px solid #dce5dc; transform: rotate(-10deg); }
.map-canvas::before { width: 48%; height: 60%; left: 25%; top: 20%; border-radius: 48% 44% 52% 40%; }
.map-canvas::after { width: 34%; height: 43%; left: 33%; top: 28%; border-color: #e4eae2; border-radius: 43% 56% 40% 52%; }
.relations { position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }
.relation-line { stroke: #a9b8ae; stroke-width: 1.5; vector-effect: non-scaling-stroke; transition: stroke .18s ease, stroke-width .18s ease; }
.relation-line.active { stroke: var(--source); stroke-width: 2.5; }
.relation-qualifies.active { stroke: var(--inference); }

.facet-prism { position: absolute; z-index: 1; left: 49%; top: 46%; width: 180px; height: 132px; overflow: visible; transform: translate(-50%, -50%); opacity: .92; pointer-events: none; }
.facet-back, .facet-crystal { stroke-linejoin: round; vector-effect: non-scaling-stroke; }
.facet-back { fill: #18211e; stroke: #71867c; stroke-width: 1.35; }
.facet-depth { fill: none; stroke: #9aa9a0; stroke-width: 1.35; stroke-linecap: round; vector-effect: non-scaling-stroke; }
.facet-crystal { fill: #1c2824; stroke: #aab7ae; stroke-width: 1.6; }
.facet-input, .facet-inner-ray, .facet-ray { fill: none; stroke-linecap: round; vector-effect: non-scaling-stroke; }
.facet-input { stroke: #d1ff45; stroke-width: 1.8; }
.facet-inner-ray { stroke: #e9e8de; stroke-width: 2; }
.facet-ray { stroke-width: 2; }
.facet-ray-source { stroke: var(--source); }
.facet-ray-inference { stroke: var(--inference); }
.facet-ray-question { stroke: var(--question); }

.map-node { position: absolute; z-index: 1; width: min(235px, 34%); min-height: 77px; padding: 12px 13px 13px 15px; transform: translate(-50%, -50%); display: flex; flex-direction: column; align-items: flex-start; text-align: left; border: 1px solid #d4ddd6; border-radius: 4px; background: var(--paper); cursor: pointer; transition: border-color .16s ease, background-color .16s ease, transform .16s ease; }
.map-node:hover { transform: translate(-50%, calc(-50% - 2px)); border-color: #7c9d8e; }
.map-node.selected { z-index: 2; border-color: var(--source); background: #f2f8f3; }
.map-node.needs-review { border-color: #cd9470; }
.node-kind { color: #53665c; font-size: 12px; line-height: 1.35; }
.node-source .node-kind { color: #236a5b; }
.node-inference .node-kind { color: #a75a43; }
.node-question .node-kind { color: #53658f; }
.node-text { margin-top: 5px; color: #26372f; font-size: 14px; line-height: 1.4; font-weight: 600; }
.node-layer { position: absolute; top: 10px; right: 10px; display: flex; gap: 2px; }
.node-layer i { width: 2px; height: 9px; display: block; background: #267666; transform: skewY(-25deg); }
.node-layer i:nth-child(2) { background: #cb684e; }
.node-layer i:nth-child(3) { background: #7f91c4; }
.node-source .node-layer i { background: #267666; }
.node-source .node-layer i:nth-child(2), .node-source .node-layer i:nth-child(3) { opacity: .45; }
.node-inference .node-layer i { opacity: .45; }
.node-inference .node-layer i:nth-child(2) { opacity: 1; }
.node-question .node-layer i { opacity: .4; }
.node-question .node-layer i:nth-child(3) { opacity: 1; }
.empty-map { position: absolute; inset: 0; display: grid; place-items: center; color: var(--muted); font-size: 14px; }
.map-caption { min-height: 35px; padding: 7px 17px; display: flex; justify-content: space-between; gap: 12px; border-top: 1px solid #dae2dc; /* taste-skill-ignore: restrained rule separates map context from canvas in an app screen */ color: #53665c; font-size: 11px; }
.map-caption > span { display: inline-flex; align-items: center; gap: 7px; }
.facet-caption, .key-facets { display: inline-flex; gap: 2px; align-items: center; }
.facet-caption b, .key-facets i { width: 3px; height: 12px; display: block; transform: skewY(-25deg); background: var(--source); }
.facet-caption b:nth-child(2), .key-facets i:nth-child(2) { background: var(--inference); }
.facet-caption b:nth-child(3), .key-facets i:nth-child(3) { background: var(--question); }

.detail-panel { min-height: 420px; padding: 0 18px 15px; display: flex; flex-direction: column; }
.detail-heading { min-height: 68px; border-bottom: 1px solid #dce3dd; /* taste-skill-ignore: separates selected node identity from its supporting source list */ }
.node-index { color: #53675c; font-family: 'DM Sans', sans-serif; font-size: 12px; font-variant-numeric: tabular-nums; }
.detail-layer { position: relative; margin: 17px 0 19px; padding: 13px 13px 13px 15px; border: 1px solid #c8d7ce; border-radius: 3px; background: #f2f7f2; }
.detail-layer::before, .detail-layer::after { content: ''; position: absolute; inset: 3px -4px -4px 3px; z-index: -1; border: 1px solid #d4e0d7; border-radius: inherit; }
.detail-layer::after { inset: 6px -7px -7px 6px; border-color: #e0e6dd; }
.detail-inference { border-color: #e0c8b8; background: #fbf5ef; }
.detail-inference::before { border-color: #ecd7c9; }
.detail-type { display: block; color: #2a7565; font-size: 12px; font-weight: 600; }
.detail-inference .detail-type { color: #a85741; }
.detail-user_input .detail-type { color: #6476a7; }
.detail-layer h3 { margin: 6px 0 0; color: #293b32; font-size: 15px; line-height: 1.5; font-weight: 600; }
.review-note { margin: 9px 0 0; display: flex; align-items: center; gap: 6px; color: #9a623b; font-size: 12px; }
.review-note span { width: 6px; height: 6px; border-radius: 50%; background: #c58a54; }
.source-section { min-height: 0; }
.source-heading { display: flex; justify-content: space-between; align-items: center; }
.source-heading h3 { margin: 0; font-size: 13px; font-weight: 600; }
.source-heading > span { color: #53665c; font-size: 12px; font-variant-numeric: tabular-nums; }
.source-entry { margin-top: 11px; padding-top: 11px; border-top: 1px solid #dce3dd; /* taste-skill-ignore: source entry boundary in an app detail list */ }
.source-meta { display: flex; justify-content: space-between; gap: 8px; color: #53665c; font-size: 12px; }
.source-entry h4 { margin: 8px 0 1px; font-size: 14px; font-weight: 600; }
.source-author { margin: 0; color: #53665c; font-size: 12px; }
.source-entry blockquote { margin: 12px 0; padding: 0 0 0 11px; border-left: 2px solid #7fa99a; color: #3c5146; font-size: 13px; line-height: 1.55; }
.source-entry a { color: #176556; text-underline-offset: 3px; font-size: 12px; font-weight: 600; }
.source-entry a:hover { color: #a64d36; }
.no-link, .no-source { color: #53665c; font-size: 12px; }
.no-source { margin: 12px 0 0; line-height: 1.55; }
.evidence-key { margin-top: auto; padding-top: 13px; display: flex; align-items: flex-start; gap: 9px; border-top: 1px solid #dce3dd; /* taste-skill-ignore: separates citation guidance from source content */ }
.evidence-key p { margin: 0; color: #53665c; font-size: 11px; line-height: 1.5; }
.evidence-key strong { color: #40594c; font-weight: 600; }
.empty-detail { justify-content: center; }
.empty-detail h2 { margin: 8px 0; font-size: 18px; }
.empty-detail p { margin: 0; color: var(--muted); font-size: 13px; }

.bottom-rail { display: grid; grid-template-columns: minmax(0, 1fr) minmax(300px, 360px); gap: 14px; margin-top: 14px; }
.conversation-panel, .task-panel { min-width: 0; padding: 13px 16px; border: 1px solid var(--line); background: #f8faf6; }
.conversation-panel { display: grid; grid-template-columns: minmax(190px, .85fr) minmax(240px, 1.35fr); align-items: center; gap: 18px; }
.bottom-title { min-width: 0; }
.bottom-title strong { display: block; margin-top: 4px; overflow-wrap: anywhere; color: #2e4237; font-size: 13px; line-height: 1.4; font-weight: 600; }
.conversation-content { min-width: 0; }
.conversation-form { display: flex; gap: 8px; }
.conversation-form input { flex: 1; min-width: 0; height: 36px; padding: 0 11px; border: 1px solid #c8d2ca; border-radius: 4px; background: #fff; color: var(--ink); font-size: 13px; }
.conversation-form input::placeholder { color: #76847b; }
.send-button { min-height: 36px; padding: 0 11px; border: 1px solid #adbdb2; border-radius: 4px; background: #eef3ed; color: #3a5145; font-size: 12px; font-weight: 600; cursor: pointer; }
.send-button:hover:not(:disabled) { background: #dfeae1; border-color: #82a194; }
.send-button:disabled { color: #53665c; cursor: not-allowed; }
.local-note { display: block; margin-top: 5px; color: #53665c; font-size: 11px; }
.local-messages { max-height: 54px; margin-bottom: 6px; overflow: auto; }
.local-messages p { margin: 0 0 3px; color: #42564a; font-size: 12px; }
.task-panel { display: flex; flex-direction: column; justify-content: center; }
.task-query { display: block; margin-top: 4px; overflow-wrap: anywhere; color: #465c50; font-size: 13px; line-height: 1.4; }
.task-state { margin-top: 8px; display: flex; align-items: center; gap: 7px; color: #64766c; font-size: 12px; }
.task-indicator { width: 7px; height: 7px; flex: none; border-radius: 50%; background: #7e8b82; }
.task-running { background: #c28742; }
.task-completed { background: #267666; }
.task-failed { background: #b94d3c; }
.task-version { margin-left: auto; color: #53665c; font-size: 12px; font-variant-numeric: tabular-nums; }

.state-screen { width: min(100%, 520px); margin: auto; padding: 64px 20px; }
.state-screen h1 { margin: 10px 0 5px; font-size: 23px; }
.state-screen p { margin: 0 0 18px; color: #62746a; font-size: 14px; }

@media (min-width: 1440px) {
  .app-shell { padding-right: 36px; padding-left: 36px; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr) 344px; gap: 18px; }
  .map-node { width: 248px; padding: 14px 15px 14px 17px; }
  .detail-panel { padding-right: 20px; padding-left: 20px; }
}

@media (max-width: 980px) {
  .app-shell { padding: 0 18px 18px; }
  .question-bar { align-items: flex-start; flex-direction: column; gap: 12px; }
  .conditions { justify-content: flex-start; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr) 285px; gap: 10px; }
  .bottom-rail { grid-template-columns: minmax(0, 1fr) 290px; gap: 10px; }
  .conversation-panel { grid-template-columns: 1fr; gap: 9px; }
}

@media (max-width: 700px) {
  .app-shell { padding: 0 16px 16px; }
  .topbar { min-height: 58px; }
  .workspace-context { display: none; }
  .quiet-button { font-size: 12px; }
  .question-bar { padding: 14px 0 13px; }
  .question-form { align-items: flex-start; flex-direction: column; }
  .question-form input { width: 100%; font-size: 19px; }
  .conditions { width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .condition { min-width: 0; }
  .workspace-grid { display: flex; flex-direction: column; }
  .map-panel { min-height: 450px; }
  .detail-panel { min-height: 0; }
  .map-heading { padding-right: 13px; padding-left: 13px; }
  .map-legend { gap: 12px; padding-right: 13px; padding-left: 13px; }
  .map-canvas { min-height: 330px; margin: 0 2px; }
  .map-node { width: min(190px, 40%); min-height: 70px; padding: 10px 9px; }
  .node-text { font-size: 12px; }
  .node-kind { font-size: 11px; }
  .map-caption { padding-right: 9px; padding-left: 9px; font-size: 11px; }
  .bottom-rail { display: flex; flex-direction: column; }
  .conversation-panel { grid-template-columns: 1fr; }
}

@media (max-width: 390px) {
  .map-panel { min-height: 420px; }
  .map-node { width: min(164px, 42%); }
  .node-layer { top: 7px; right: 7px; }
  .node-text { font-size: 11px; }
  .map-count { gap: 3px; font-size: 11px; }
  .map-caption { align-items: flex-start; flex-direction: column; gap: 3px; }
}

@media (prefers-reduced-motion: reduce) {
  html { scroll-behavior: auto !important; }
  *, *::before, *::after { animation-duration: .01ms !important; animation-iteration-count: 1 !important; }
}

/* Signal Field: a high-contrast research instrument for the workspace. */
:root {
  color-scheme: dark;
  color: #e9e8de;
  background: #101313;
  --ground: #101313;
  --surface: #171c1b;
  --paper: #1d2320;
  --ink: #e9e8de;
  --muted: #929b94;
  --line: #303a36;
  --source: #6ed4bc;
  --inference: #ff977c;
  --question: #adadff;
  --condition: #d1ff45;
}

body { background: #101313; }
.app-shell { padding-right: 28px; padding-left: 28px; }
.topbar { border-color: #303a36; }
.brand { color: #e9e8de; }
.brand small, .workspace-context, .quiet-button { color: #929b94; }
.context-dot { background: #d1ff45; }
.quiet-button:hover:not(:disabled) { border-color: #47504a; background: #1d2320; }
.question-bar { padding-top: 23px; padding-bottom: 16px; }
.question-editor > label, .condition span { color: #929b94; }
.question-editor > label { font-family: 'DM Mono', monospace; font-size: 10px; text-transform: uppercase; }
.question-form input { color: #e9e8de; }
.question-form input { font-size: 28px; }
.question-form input:focus-visible { border-color: #d1ff45; }
.primary-button { border-color: #d1ff45; background: #d1ff45; color: #171b13; font-weight: 700; }
.primary-button:hover { border-color: #e0ff83; background: #e0ff83; }
.question-notice { color: #ff977c; }
.condition { min-width: 0; border-color: #303a36; background: #171c1b; }
.condition strong { color: #e9e8de; }
.workspace-grid { grid-template-columns: minmax(0, 1fr) 340px; gap: 12px; }
.map-panel, .detail-panel, .conversation-panel, .task-panel { border-color: #303a36; background: #171c1b; }
.map-panel, .detail-panel { min-height: 0; }
.map-heading { min-height: 57px; padding: 12px 17px 7px; }
.map-heading h1, .detail-heading h2 { color: #e9e8de; font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 15px; font-weight: 600; }
.map-count { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.map-count strong { color: #d1ff45; font-family: 'DM Mono', monospace; font-size: 12px; }
.map-count i { background: #47504a; }
.map-legend { gap: 16px; padding-right: 17px; padding-left: 17px; color: #aab2aa; font-size: 11px; }
.source-mark { border-color: #6ed4bc; background: #203b35; }
.inference-mark { border-color: #ff977c; background: #472d27; }
.question-mark { border-color: #adadff; background: #2c2d49; }
.map-canvas { margin-right: 0; margin-left: 0; background-color: #121716; background-image: linear-gradient(#202724 1px, transparent 1px), linear-gradient(90deg, #202724 1px, transparent 1px); background-size: 32px 32px; }
.map-canvas::before, .map-canvas::after { border-color: #303a36; }
.relations { pointer-events: none; }
.relation-line { stroke: #57645c; stroke-dasharray: 4 5; }
.relation-line.active { stroke: #d1ff45; }
.relation-qualifies.active { stroke: #ff977c; }
.facet-prism { opacity: 1; }
.facet-back { fill: #18211e; stroke: #71867c; }
.facet-depth { stroke: #aab7ae; }
.facet-crystal { fill: #1c2824; stroke: #aab7ae; }
.map-node { width: min(235px, 34%); min-height: 79px; padding: 11px 13px; border-color: #47504a; border-radius: 2px; background: #1d2320; }
.map-node:hover { border-color: #8b9b8e; }
.map-node.selected { border-color: #d1ff45; background: #252d20; box-shadow: 3px 3px 0 #d1ff45; }
.map-node.needs-review { border-color: #ff977c; }
.node-kind { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.node-source .node-kind { color: #6ed4bc; }
.node-inference .node-kind { color: #ff977c; }
.node-question .node-kind { color: #adadff; }
.node-text { color: #e9e8de; font-size: 13px; }
.node-layer i { background: #6ed4bc; }
.node-layer i:nth-child(2) { background: #ff977c; }
.node-layer i:nth-child(3) { background: #adadff; }
.empty-map { color: #929b94; }
.map-caption { border-color: #303a36; color: #929b94; font-family: 'DM Mono', monospace; font-size: 9px; }
.detail-panel { padding-right: 17px; padding-left: 17px; }
.detail-heading { min-height: 57px; border-color: #303a36; }
.node-index, .source-heading > span { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-layer { margin-top: 17px; border-color: #405248; border-radius: 2px; background: #1b2924; }
.detail-layer::before { border-color: #304139; }
.detail-layer::after { border-color: #28332e; }
.detail-inference { border-color: #68443a; background: #2b211e; }
.detail-inference::before { border-color: #52372f; }
.detail-type { color: #6ed4bc; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-inference .detail-type { color: #ff977c; }
.detail-user_input .detail-type { color: #adadff; }
.detail-layer h3 { color: #e9e8de; font-size: 14px; }
.review-note { color: #ffb478; }
.review-note span { background: #ff977c; }
.source-heading h3 { color: #e9e8de; }
.source-entry, .evidence-key { border-color: #303a36; }
.source-meta, .source-author, .no-link, .no-source { color: #929b94; }
.source-entry h4 { color: #e9e8de; }
.source-entry blockquote { border-color: #6ed4bc; color: #c8cdc5; }
.source-entry a { color: #d1ff45; }
.source-entry a:hover { color: #ff977c; }
.evidence-key p { color: #929b94; }
.evidence-key strong { color: #e9e8de; }
.conversation-panel, .task-panel { padding: 14px 17px; }
.bottom-title strong { color: #e9e8de; }
.conversation-form input { border-color: #47504a; border-radius: 2px; background: #111614; color: #e9e8de; }
.conversation-form input::placeholder { color: #89938b; }
.send-button { border-color: #56654e; border-radius: 2px; background: #252d20; color: #d1ff45; }
.send-button:hover:not(:disabled) { border-color: #d1ff45; background: #303d25; }
.send-button:disabled { color: #929b94; }
.local-note, .local-messages p { color: #929b94; }
.task-query { color: #c4c8bd; }
.task-state { color: #aab2aa; font-family: 'DM Mono', monospace; font-size: 10px; }
.task-indicator { background: #929b94; }
.task-running { background: #d1ff45; box-shadow: 0 0 10px #d1ff4580; }
.task-completed { background: #6ed4bc; }
.task-failed { background: #ff735e; }
.task-version { color: #929b94; }
.state-screen h1 { color: #e9e8de; }
.state-screen p { color: #929b94; }
button:focus-visible, input:focus-visible, a:focus-visible { outline-color: #d1ff45; }

@media (max-width: 980px) {
  .app-shell { padding-right: 18px; padding-left: 18px; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr) 300px; gap: 10px; }
}

@media (max-width: 700px) {
  .app-shell { padding-right: 16px; padding-left: 16px; }
  .workspace-grid { display: flex; flex-direction: column; }
  .map-panel { min-height: 450px; }
  .detail-panel { min-height: 0; }
  .map-node { width: min(190px, 40%); }
  .question-form input { font-size: 20px; }
}

/* Tree-based workspace canvas. */
:root {
  color-scheme: light;
  color: #17233b;
  background: #f3f5f9;
  --ground: #f3f5f9;
  --surface: #ffffff;
  --paper: #ffffff;
  --ink: #17233b;
  --muted: #66738a;
  --line: #dbe1eb;
  --source: #8faeff;
  --inference: #66d5c0;
  --question: #f2bf68;
  --condition: #c4a0e8;
}

body { color: #17233b; background: #f3f5f9; }
.app-shell { padding: 0 42px 34px; }
.topbar { min-height: 78px; border-color: #dce2eb; }
.brand { gap: 14px; color: #18243b; }
.brand-icon { width: 48px; height: 48px; flex: none; display: grid; place-items: center; border-radius: 14px; background: #142139; }
.prism-mark { width: 38px; height: 38px; overflow: visible; }
.prism-mark path { fill: none; stroke: #83e5d2; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.brand > span:last-child { font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 17px; }
.brand small, .workspace-context, .quiet-button { color: #68768e; }
.context-dot { background: #67d8c1; }
.quiet-button { border-color: #dce2eb; border-radius: 6px; }
.quiet-button:hover:not(:disabled) { border-color: #b6c4da; background: #eaf0f8; }
.question-bar { align-items: center; padding: 22px 0 20px; }
.question-editor > label { color: #6f7d93; font-family: 'DM Mono', monospace; font-size: 10px; }
.question-form input { color: #17233b; font-size: 24px; }
.primary-button { border-color: #1d3153; border-radius: 6px; background: #1d3153; color: #fff; }
.primary-button:hover { border-color: #293f65; background: #293f65; }
.question-notice { color: #a34b4d; }
.conditions { gap: 8px; }
.condition { min-width: 0; border-color: #dce2eb; border-radius: 6px; background: #fff; }
.condition span { color: #6f7d93; }
.condition strong { color: #243650; }

.workspace-grid { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px; min-height: 0; }
.map-panel { min-height: 0; padding: 24px 30px 18px; border: 0; border-radius: 16px; background: #101c34; color: #e6edff; }
.map-heading { min-height: 42px; padding: 0 8px 12px; }
.map-heading h1 { margin: 0; color: #9ab3ff; font-family: 'DM Sans', sans-serif; font-size: 12px; font-weight: 700; }
.map-count { color: #a9b7d4; font-family: 'DM Mono', monospace; font-size: 10px; }
.map-count strong { color: #dce6ff; font-family: 'DM Mono', monospace; font-size: 12px; }
.map-count i { background: #34415a; }
.map-legend { gap: 19px; padding: 0 8px 8px; color: #ced8ef; font-size: 11px; }
.source-mark { border-color: #8faeff; background: #8faeff; }
.inference-mark { border-color: #66d5c0; background: #66d5c0; }
.question-mark { border-color: #f2bf68; background: #f2bf68; }
.map-canvas { min-height: 460px; margin: 0; overflow: hidden; background: transparent; }
.map-canvas::before, .map-canvas::after { display: none; }
.relations { position: absolute; z-index: 0; inset: 0; width: 100%; height: 100%; overflow: visible; pointer-events: none; }
.relation-line { fill: none; stroke: #8495b3; stroke-width: 2; stroke-dasharray: none; stroke-linecap: round; stroke-linejoin: round; opacity: .78; vector-effect: non-scaling-stroke; }
.relation-line.active { stroke: #e0e9ff; stroke-width: 2.8; opacity: 1; }
.relation-qualifies { stroke: #66d5c0; }
.relation-qualifies.active { stroke: #8be6d4; }
.map-node { z-index: 2; width: min(260px, 28%); min-height: 0; padding: 8px 0 8px 14px; transform: translateY(-50%); border: 0; border-radius: 0; background: transparent; color: #e9efff; cursor: pointer; }
.map-node::before { content: ''; position: absolute; top: 50%; left: 0; width: 7px; height: 7px; transform: translate(-50%, -50%); border: 1px solid #101c34; border-radius: 50%; background: #8faeff; }
.map-node.node-user_input { transform: translate(-100%, -50%); padding-right: 12px; padding-left: 0; text-align: left; }
.map-node.node-user_input::before { right: 0; left: auto; transform: translate(50%, -50%); background: #e6edff; }
.map-node:hover, .map-node.selected { border: 0; background: transparent; box-shadow: none; }
.map-node.selected::before { box-shadow: 0 0 0 4px #fff3; }
.map-node.needs-review::before { background: #f2bf68; }
.node-kind { display: block; margin-bottom: 4px; color: #aab9d7; font-family: 'DM Mono', monospace; font-size: 10px; }
.node-source .node-kind { color: #8faeff; }
.node-inference .node-kind { color: #66d5c0; }
.node-user_input .node-kind { color: #dce6ff; }
.node-text { display: block; margin: 0; color: #f0f3fb; font-size: 14px; line-height: 1.4; font-weight: 600; }
.node-layer { display: none; }
.empty-map { color: #aab9d7; }
.map-caption { min-height: 37px; padding: 10px 8px 0; border: 0; color: #afbedc; font-size: 12px; }
.facet-caption b, .key-facets i { background: #8faeff; }
.facet-caption b:nth-child(2), .key-facets i:nth-child(2) { background: #66d5c0; }
.facet-caption b:nth-child(3), .key-facets i:nth-child(3) { background: #c4a0e8; }

.detail-panel { min-height: 0; padding: 0 24px 22px; border: 1px solid #dce2eb; border-radius: 8px; background: #fff; color: #17233b; }
.detail-heading { min-height: 60px; border-color: #e3e7ee; }
.detail-heading h2, .map-heading h1 { color: #9ab3ff; }
.detail-heading h2 { color: #243650; }
.node-index, .source-heading > span { color: #69778d; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-layer { border-color: #d9e4f4; border-radius: 6px; background: #f4f7fc; }
.detail-layer::before, .detail-layer::after { display: none; }
.detail-inference { border-color: #f0debd; background: #fff9ee; }
.detail-type, .detail-inference .detail-type, .detail-user_input .detail-type { color: #536fba; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-layer h3 { color: #18263f; font-size: 16px; }
.review-note { color: #9a6c25; }
.review-note span { background: #d9a33e; }
.source-heading h3, .source-entry h4 { color: #1c2b43; }
.source-entry, .evidence-key { border-color: #e1e6ee; }
.source-meta, .source-author, .no-link, .no-source { color: #65738a; }
.source-entry blockquote { border-color: #67bfae; color: #35465f; }
.source-entry a { color: #385ca9; }
.source-entry a:hover { color: #b34755; }
.evidence-key p { color: #65738a; }
.evidence-key strong { color: #344761; }
.bottom-rail { grid-template-columns: minmax(0, 1fr) minmax(300px, 360px); }
.conversation-panel, .task-panel { border-color: #dce2eb; border-radius: 8px; background: #fff; }
.bottom-title strong { color: #1c2b43; }
.conversation-form input { border-color: #d3dce9; border-radius: 6px; background: #fff; color: #17233b; }
.conversation-form input::placeholder { color: #7a879b; }
.send-button { border-color: #d3dce9; border-radius: 6px; background: #edf2fa; color: #253d67; }
.send-button:hover:not(:disabled) { border-color: #aabbd8; background: #e1eafa; }
.send-button:disabled { color: #77859b; }
.local-note, .local-messages p, .task-query { color: #65738a; }
.task-state { color: #596982; font-family: 'DM Mono', monospace; font-size: 10px; }
.task-indicator { background: #8591a2; }
.task-running { background: #66c8b3; box-shadow: 0 0 7px #66c8b355; }
.task-completed { background: #51aa92; }
.task-failed { background: #c94e5c; }
.task-version { color: #748198; }
.state-screen h1 { color: #17233b; }
.state-screen p { color: #66738a; }
button:focus-visible, input:focus-visible, a:focus-visible { outline-color: #8faeff; }

@media (max-width: 980px) {
  .app-shell { padding-right: 22px; padding-left: 22px; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr); }
  .bottom-rail { grid-template-columns: minmax(0, 1fr) 300px; }
}

@media (max-width: 700px) {
  .app-shell { padding-right: 14px; padding-left: 14px; }
  .topbar { min-height: 68px; }
  .brand-icon { width: 42px; height: 42px; border-radius: 12px; }
  .prism-mark { width: 34px; height: 34px; }
  .workspace-context { display: none; }
  .question-bar { align-items: flex-start; }
  .question-form { align-items: flex-start; flex-direction: column; }
  .question-form input { width: 100%; min-width: 0; font-size: 19px; }
  .conditions { width: 100%; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .condition { min-width: 0; }
  .map-panel { padding: 19px 14px 13px; border-radius: 12px; }
  .map-heading { padding-right: 3px; padding-left: 3px; }
  .map-legend { gap: 12px; padding-right: 3px; padding-left: 3px; }
  .map-canvas { min-height: 390px; }
  .map-node { width: min(210px, 29%); padding-left: 10px; }
  .map-node.node-user_input { width: min(210px, 29%); }
  .node-text { font-size: 12px; }
  .node-kind { font-size: 9px; }
  .map-caption { align-items: flex-start; flex-direction: column; gap: 5px; padding-right: 3px; padding-left: 3px; }
  .detail-panel { padding-right: 16px; padding-left: 16px; }
  .bottom-rail { display: flex; flex-direction: column; }
  .conversation-panel { grid-template-columns: 1fr; gap: 9px; }
}

/* Restore the Signal Field workspace while keeping the revised brand icon. */
:root {
  color-scheme: dark;
  color: #e9e8de;
  background: #101313;
  --ground: #101313;
  --surface: #171c1b;
  --paper: #1d2320;
  --ink: #e9e8de;
  --muted: #929b94;
  --line: #303a36;
  --source: #6ed4bc;
  --inference: #ff977c;
  --question: #adadff;
}

body { color: #e9e8de; background: #101313; }
.app-shell { padding: 0 28px 24px; }
.topbar { min-height: 64px; border-color: #303a36; }
.brand { gap: 11px; color: #e9e8de; }
.brand-icon { width: 48px; height: 48px; flex: none; display: grid; place-items: center; border: 1px solid #35454c; border-radius: 12px; background: #142139; }
.prism-mark { width: 38px; height: 38px; overflow: visible; }
.prism-mark path { fill: none; stroke: #83e5d2; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.brand small, .workspace-context, .quiet-button { color: #929b94; }
.context-dot { background: #d1ff45; }
.quiet-button { border-color: transparent; border-radius: 4px; }
.quiet-button:hover:not(:disabled) { border-color: #47504a; background: #1d2320; }
.question-bar { align-items: flex-end; padding: 20px 0 17px; }
.question-editor > label { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.question-form input { color: #e9e8de; font-size: 25px; }
.question-form input:focus-visible { border-color: #d1ff45; }
.primary-button { border-color: #d1ff45; border-radius: 4px; background: #d1ff45; color: #171b13; font-weight: 700; }
.primary-button:hover { border-color: #e0ff83; background: #e0ff83; }
.condition { border-color: #303a36; border-radius: 4px; background: #171c1b; }
.condition span { color: #929b94; }
.condition strong { color: #e9e8de; }
.workspace-grid { grid-template-columns: minmax(0, 1fr) 340px; gap: 12px; }
.map-panel, .detail-panel, .conversation-panel, .task-panel { border: 1px solid #303a36; border-radius: 0; background: #171c1b; color: #e9e8de; }
.map-panel, .detail-panel { min-height: 420px; }
.map-panel { padding: 0; }
.map-heading { min-height: 57px; padding: 12px 17px 7px; }
.map-heading h1, .detail-heading h2 { color: #e9e8de; font-family: 'DM Sans', 'Microsoft YaHei', sans-serif; font-size: 15px; font-weight: 600; }
.map-count { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.map-count strong { color: #d1ff45; font-family: 'DM Mono', monospace; font-size: 12px; }
.map-count i { background: #47504a; }
.map-legend { gap: 16px; padding: 0 17px 10px; color: #aab2aa; font-size: 11px; }
.source-mark { border-color: #6ed4bc; background: #203b35; }
.inference-mark { border-color: #ff977c; background: #472d27; }
.question-mark { border-color: #adadff; background: #2c2d49; }
.map-canvas { min-height: 390px; margin: 0 8px; background-color: #121716; background-image: linear-gradient(#202724 1px, transparent 1px), linear-gradient(90deg, #202724 1px, transparent 1px); background-size: 32px 32px; }
.map-canvas::before, .map-canvas::after { display: none; }
.relations { z-index: 0; }
.relation-line { stroke: #57645c; stroke-width: 1.5; stroke-dasharray: 4 5; opacity: .9; }
.relation-line.active { stroke: #d1ff45; stroke-width: 2.4; opacity: 1; }
.relation-qualifies.active { stroke: #ff977c; }
.map-node { z-index: 2; width: min(235px, 34%); min-height: 76px; padding: 11px 13px; transform: translate(-50%, -50%); border: 1px solid #47504a; border-radius: 2px; background: #1d2320; color: #e9e8de; text-align: left; transition: border-color 150ms ease, background-color 150ms ease; }
.map-node:hover { transform: translate(-50%, -50%); border-color: #8b9b8e; }
.map-node.node-user_input:hover { transform: translate(-100%, -50%); }
.map-node.selected { border-color: #d1ff45; background: #252d20; box-shadow: 3px 3px 0 #d1ff45; }
.map-node.needs-review { border-color: #ff977c; }
.node-kind { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.node-source .node-kind { color: #6ed4bc; }
.node-inference .node-kind { color: #ff977c; }
.node-user_input .node-kind { color: #adadff; }
.node-text { color: #e9e8de; font-size: 13px; }
.node-content { display: block; transform-origin: center center; transition: transform 150ms ease; }
.map-node.node-user_input .node-content { transform-origin: right center; }
@media (hover: hover) and (pointer: fine) {
  .map-node:hover .node-content { transform: translateY(-3px) scale(1.025); }
}
.node-layer { display: flex; }
.node-layer i { background: #6ed4bc; }
.node-layer i:nth-child(2) { background: #ff977c; }
.node-layer i:nth-child(3) { background: #adadff; }
.map-caption { min-height: 36px; padding: 8px 17px; border: 0; color: #929b94; font-family: 'DM Mono', monospace; font-size: 9px; }
.detail-panel { padding-right: 17px; padding-left: 17px; }
.detail-heading { min-height: 57px; border-color: #303a36; }
.node-index, .source-heading > span { color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-layer { border-color: #405248; border-radius: 2px; background: #1b2924; }
.detail-layer::before, .detail-layer::after { display: none; }
.detail-inference { border-color: #68443a; background: #2b211e; }
.detail-type { color: #6ed4bc; font-family: 'DM Mono', monospace; font-size: 10px; }
.detail-inference .detail-type { color: #ff977c; }
.detail-user_input .detail-type { color: #adadff; }
.detail-layer h3 { color: #e9e8de; font-size: 14px; }
.review-note { color: #ffb478; }
.review-note span { background: #ff977c; }
.source-heading h3, .source-entry h4 { color: #e9e8de; }
.source-entry, .evidence-key { border-color: #303a36; }
.source-meta, .source-author, .no-link, .no-source { color: #929b94; }
.source-entry blockquote { border-color: #6ed4bc; color: #c8cdc5; }
.source-entry a { color: #d1ff45; }
.source-entry a:hover { color: #ff977c; }
.evidence-key p { color: #929b94; }
.evidence-key strong { color: #e9e8de; }
.conversation-panel, .task-panel { padding: 14px 17px; }
.bottom-title strong { color: #e9e8de; }
.conversation-form input { border-color: #47504a; border-radius: 2px; background: #111614; color: #e9e8de; }
.conversation-form input::placeholder { color: #89938b; }
.send-button { border-color: #56654e; border-radius: 2px; background: #252d20; color: #d1ff45; }
.send-button:hover:not(:disabled) { border-color: #d1ff45; background: #303d25; }
.send-button:disabled, .local-note, .local-messages p, .task-query { color: #929b94; }
.task-state { color: #aab2aa; font-family: 'DM Mono', monospace; font-size: 10px; }
.task-indicator { background: #929b94; }
.task-running { background: #d1ff45; }
.task-completed { background: #6ed4bc; }
.task-failed { background: #ff735e; }
.task-version { color: #929b94; }
button:focus-visible, input:focus-visible, a:focus-visible { outline-color: #d1ff45; }

@media (prefers-reduced-motion: reduce) {
  .map-node { transition: border-color 120ms ease, background-color 120ms ease; }
  .map-node .node-content { transition: none; }
  .map-node:hover .node-content { transform: none; }
}

@media (max-width: 980px) {
  .app-shell { padding-right: 18px; padding-left: 18px; }
  .workspace-grid { grid-template-columns: minmax(0, 1fr) 300px; }
}

@media (max-width: 700px) {
  .app-shell { padding-right: 16px; padding-left: 16px; }
  .workspace-grid { display: flex; flex-direction: column; }
  .map-panel { min-height: 450px; }
  .detail-panel { min-height: 0; }
  .map-node { width: min(190px, 40%); min-height: 70px; padding: 10px 9px; }
  .node-text { font-size: 12px; }
  .node-kind { font-size: 9px; }
  .question-form input { font-size: 20px; }
}

/* A02 fixed-layer graph controls. */
.map-heading { gap: 10px; }
.map-tools { display: flex; align-items: center; gap: 3px; }
.map-tools button { width: 28px; height: 28px; flex: none; display: grid; place-items: center; padding: 0; border: 1px solid #3b4947; border-radius: 3px; background: #1d2524; color: #d9e3df; cursor: pointer; }
.map-tools button:hover:not(:disabled) { border-color: #71827b; background: #26302e; color: #d1ff45; }
.map-tools button:disabled { opacity: .42; cursor: default; }
.map-tools svg { width: 15px; height: 15px; fill: none; stroke: currentColor; stroke-width: 1.7; stroke-linecap: round; stroke-linejoin: round; }
.zoom-level { min-width: 34px; color: #aab2aa; text-align: center; font: 10px 'DM Mono', monospace; }
.map-tools .branch-toggle { margin-left: 3px; color: #6ed4bc; }
.map-tools .branch-toggle:disabled { color: #929b94; }
.map-canvas { overflow: auto; overscroll-behavior: contain; scrollbar-color: #47504a #121716; scrollbar-width: thin; cursor: grab; }
.map-canvas.is-panning { cursor: grabbing; user-select: none; }
.map-canvas:focus-visible { outline: 2px solid #d1ff45; outline-offset: -2px; }
.map-canvas:focus:not(:focus-visible) { outline: none; }
.map-stage { position: relative; width: 100%; min-width: 640px; transform-origin: top left; }
.map-node.node-user_input { transform: translate(-50%, -50%); padding-right: 13px; padding-left: 13px; text-align: left; }
.map-node.node-user_input::before { right: auto; left: 0; transform: translate(-50%, -50%); }
.map-node.node-user_input:hover { transform: translate(-50%, -50%); }

@media (max-width: 700px) {
  .map-heading { flex-wrap: wrap; }
  .map-tools { gap: 2px; }
  .map-tools button { width: 26px; height: 26px; }
  .map-count { margin-left: auto; }
  .map-node.node-user_input { width: min(210px, 29%); }
}
/* A02 interaction layer: draggable cards, readable relations, focus detail. */
.node-shell {
  position: absolute;
  z-index: 2;
  width: min(235px, 30%);
}

.node-shell.selected { z-index: 4; }

.node-shell .map-node,
.node-shell .map-node:hover,
.node-shell .map-node.node-user_input,
.node-shell .map-node.node-user_input:hover {
  position: static;
  width: 100%;
  transform: none;
}

.node-shell .map-node { transition: border-color 150ms ease, background-color 150ms ease, box-shadow 150ms ease; }
.node-shell .map-node:hover { background: #232c26; box-shadow: 2px 2px 0 #3b4947; }
.node-shell .map-node.selected { border-color: #d1ff45; }

.node-grip { cursor: grab; touch-action: none; }
.node-grip:active, .is-dragging .node-grip { cursor: grabbing; }
.is-dragging .map-node { border-color: #d1ff45; box-shadow: 0 12px 28px #0009; }

.node-expand {
  position: absolute;
  right: -9px;
  bottom: -11px;
  z-index: 5;
  height: 24px;
  padding: 0 9px;
  border: 1px solid #3b4947;
  border-radius: 12px;
  background: #131917;
  color: #aab2aa;
  font: 10px/22px 'DM Mono', monospace;
  cursor: pointer;
  opacity: 0;
  transform: translateY(2px);
  transition: opacity 140ms ease, transform 140ms ease, color 140ms ease, border-color 140ms ease;
}

.node-shell:hover .node-expand,
.node-shell.expanded .node-expand,
.node-expand:focus-visible { opacity: 1; transform: none; }
.node-expand:hover { border-color: #d1ff45; color: #d1ff45; }

.node-fold {
  position: absolute;
  left: -9px;
  top: -11px;
  z-index: 5;
  height: 24px;
  min-width: 24px;
  padding: 0 6px;
  border: 1px solid #d1ff45;
  border-radius: 12px;
  background: #1d2524;
  color: #d1ff45;
  font: 10px/22px 'DM Mono', monospace;
  cursor: pointer;
}

.node-shell .node-text {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 3;
}

.fold-summary { margin-left: 6px; color: #d1ff45; font: 10px 'DM Mono', monospace; }

.relation-legend {
  display: flex;
  flex-wrap: wrap;
  gap: 12px;
  padding: 0 17px 9px;
  color: #8c968f;
  font: 10px 'DM Mono', monospace;
}

.relation-legend span { display: inline-flex; align-items: center; gap: 5px; }
.relation-legend i { width: 18px; border-top: 1.5px solid currentColor; }
.relation-legend .line-addresses { color: #9fb4c7; }
.relation-legend .line-supports { color: #6ed4bc; }
.relation-legend .line-rebuts { color: #ff977c; }
.relation-legend .line-qualifies { color: #e3c46a; }
.relation-legend .line-depends_on { color: #adadff; }
.relation-legend .line-addresses i { border-top-style: dashed; }
.relation-legend .line-qualifies i { border-top-style: dashed; }
.relation-legend .line-depends_on i { border-top-style: dotted; }

.relation-line {
  fill: none;
  stroke: #57645c;
  stroke-width: 1.4;
  opacity: .55;
  transition: opacity 140ms ease, stroke-width 140ms ease;
}

.relation-line.active {
  opacity: 1;
  stroke-width: 2.4;
  filter: drop-shadow(0 0 4px rgba(209, 255, 69, .32));
}

.relation-line.relation-addresses { stroke: #9fb4c7; stroke-dasharray: 7 4; }
.relation-line.relation-supports { stroke: #6ed4bc; stroke-dasharray: none; }
.relation-line.relation-rebuts { stroke: #ff977c; stroke-dasharray: 14 3 2 3; }
.relation-line.relation-qualifies { stroke: #e3c46a; stroke-dasharray: 5 5; }
.relation-line.relation-depends_on { stroke: #adadff; stroke-dasharray: 1 4; stroke-linecap: round; }

.map-canvas { max-height: min(620px, 68vh); }

.node-focus-layer {
  position: fixed;
  inset: 0;
  z-index: 80;
  display: grid;
  place-items: center;
  padding: 20px;
  background: rgba(8, 12, 11, .66);
  backdrop-filter: blur(3px);
}

.node-focus-card {
  width: min(560px, 100%);
  max-height: calc(100vh - 40px);
  overflow: auto;
  padding: 20px 22px 22px;
  border: 1px solid #4b5b52;
  background: #161d1a;
  color: #e9e8de;
  box-shadow: 0 24px 70px #000a;
  transform-origin: top left;
  overscroll-behavior: contain;
}

.node-focus-card:focus { outline: none; }
.focus-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 12px; }
.focus-kind { color: #929b94; font: 10px 'DM Mono', monospace; letter-spacing: .04em; }

.focus-close {
  width: 30px;
  height: 30px;
  flex: none;
  display: grid;
  place-items: center;
  padding: 0;
  border: 1px solid #3b4947;
  border-radius: 3px;
  background: #1d2524;
  color: #d9e3df;
  font-size: 18px;
  line-height: 1;
  cursor: pointer;
}
.focus-close:hover { border-color: #d1ff45; color: #d1ff45; }

.node-focus-card h2 { margin: 9px 0 0; font-size: 20px; line-height: 1.45; font-weight: 600; }
.focus-review { margin: 10px 0 0; color: #ffb478; font-size: 12px; }
.focus-section { margin-top: 16px; border-top: 1px solid #2b3531; padding-top: 12px; }
.focus-section h3 { margin: 0 0 8px; color: #929b94; font: 10px 'DM Mono', monospace; font-weight: 400; letter-spacing: .04em; }
.focus-section h3 span { color: #d1ff45; }

.focus-relation-list { display: grid; gap: 7px; margin: 0; padding: 0; list-style: none; }
.focus-relation-list li { display: grid; grid-template-columns: 14px auto 1fr; align-items: start; gap: 6px; font-size: 12px; line-height: 1.5; }
.focus-direction { color: #929b94; }
.focus-relation-kind { font: 10px 'DM Mono', monospace; white-space: nowrap; padding-top: 1px; }
.focus-relation-kind.kind-addresses { color: #9fb4c7; }
.focus-relation-kind.kind-supports { color: #6ed4bc; }
.focus-relation-kind.kind-rebuts { color: #ff977c; }
.focus-relation-kind.kind-qualifies { color: #e3c46a; }
.focus-relation-kind.kind-depends_on { color: #adadff; }
.focus-relation-text { color: #c8cdc5; }

.focus-empty { margin: 14px 0 0; color: #929b94; font-size: 12px; }
.focus-foot { margin: 18px 0 0; border-top: 1px solid #2b3531; padding-top: 10px; color: #7f8a83; font: 10px 'DM Mono', monospace; }

/* A03：来源详情。先说明这条观点是什么性质，再给出可核对的原句与链接。 */
.detail-sub { margin: 3px 0 0; color: #8b968f; font-size: 11.5px; }

.provenance { margin-top: 12px; padding: 10px 12px 11px; border: 1px dashed #3d4a45; background: #141a18; }
.provenance + .source-section { margin-top: 14px; }
.provenance-title { margin: 0; color: #e9e8de; font-size: 12.5px; font-weight: 600; line-height: 1.45; }
.provenance-body { margin: 4px 0 0; color: #a4aea7; font-size: 12px; line-height: 1.55; }
.provenance-source { border-color: rgba(110, 212, 188, 0.5); background: rgba(110, 212, 188, 0.06); }
.provenance-source .provenance-title { color: #6ed4bc; }
.provenance-inference { border-color: rgba(255, 151, 124, 0.5); background: rgba(255, 151, 124, 0.06); }
.provenance-inference .provenance-title { color: #ff977c; }
.provenance-user_input { border-color: rgba(173, 173, 255, 0.45); background: rgba(173, 173, 255, 0.05); }
.provenance-user_input .provenance-title { color: #adadff; }

.source-card { margin-top: 12px; padding: 12px 13px 11px; border: 1px solid #303a36; border-left: 2px solid #4b6159; background: #141a18; }
.source-card.has-link { border-left-color: #6ed4bc; }
.source-card-head { display: flex; align-items: center; gap: 8px; }
.source-index { display: inline-grid; place-items: center; width: 17px; height: 17px; border: 1px solid #3d4a45; color: #9fb4c7; font: 10px 'DM Mono', monospace; }
.source-scope { color: #6ed4bc; font-size: 11px; letter-spacing: 0.06em; }
.source-provider { margin-left: auto; border: 1px solid #303a36; padding: 1px 6px; color: #929b94; font-size: 10.5px; }
.source-title { margin: 9px 0 2px; color: #e9e8de; font-size: 14.5px; font-weight: 600; line-height: 1.4; }
.source-author { display: flex; gap: 6px; margin: 0; color: #929b94; font-size: 12px; }
.source-author-label { color: #6c7a73; }
.source-quote { margin: 10px 0 8px; padding-left: 10px; border-left: 2px solid #2f4b44; color: #c8cdc5; font-size: 13px; line-height: 1.65; }
.source-quote.is-clamped { display: -webkit-box; -webkit-box-orient: vertical; -webkit-line-clamp: 4; overflow: hidden; }
.source-scope-note { margin: 0 0 8px; color: #92816a; font-size: 11px; line-height: 1.5; }
.source-more { padding: 0; border: 0; background: none; color: #d1ff45; font-size: 11.5px; text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
.source-more:hover { color: #ff977c; }
.source-links { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 10px; margin-top: 10px; font-size: 11.5px; }
.source-link { padding-bottom: 1px; border-bottom: 1px solid rgba(209, 255, 69, 0.4); color: #d1ff45; text-decoration: none; }
.source-link:hover { border-color: #ff977c; color: #ff977c; }
.source-host { color: #6c7a73; font: 10.5px 'DM Mono', monospace; }
.source-copy { padding: 3px 8px; border: 1px solid #303a36; background: transparent; color: #c8cdc5; font-size: 11px; cursor: pointer; }
.source-copy:hover { border-color: #d1ff45; color: #d1ff45; }
.source-no-link { color: #929b94; }
.source-id { max-width: 42%; margin-left: auto; overflow: hidden; color: #5d6a64; font: 10px 'DM Mono', monospace; white-space: nowrap; text-overflow: ellipsis; }

.focus-provenance { margin: 6px 0 0; color: #a4aea7; font-size: 12px; }
.source-section, .node-focus-card { scrollbar-width: thin; scrollbar-color: #3d4a45 transparent; }
.source-section::-webkit-scrollbar, .node-focus-card::-webkit-scrollbar { width: 8px; }
.source-section::-webkit-scrollbar-track, .node-focus-card::-webkit-scrollbar-track { background: transparent; }
.source-section::-webkit-scrollbar-thumb, .node-focus-card::-webkit-scrollbar-thumb { background: #3d4a45; border-radius: 4px; }

.copy-toast { position: fixed; left: 50%; bottom: 26px; z-index: 80; padding: 9px 15px; background: #d1ff45; color: #101313; font-size: 12px; font-weight: 600; transform: translateX(-50%); }

@media (min-width: 701px) {
  /* Keep the map and the citation column in view together: long source lists scroll
     inside the panel instead of stretching the whole page. */
  .detail-panel { max-height: calc(100vh - 180px); }
  .source-section { flex: 1 1 auto; overflow-y: auto; padding-right: 4px; overscroll-behavior: contain; }
}

@media (max-width: 700px) {
  .map-stage { min-width: 0; }
  .map-canvas { max-height: none; }
  .node-shell { width: min(300px, 78%); }
  .node-expand { opacity: 1; transform: none; }
  .relation-legend { gap: 9px; padding: 0 12px 8px; font-size: 9px; }
  .node-focus-layer { padding: 12px; }
  .node-focus-card { padding: 16px 16px 18px; max-height: calc(100vh - 24px); }
  .node-focus-card h2 { font-size: 17px; }
  .source-card { padding: 11px 12px 10px; }
  .source-id { max-width: 100%; margin-left: 0; }
}

@media (prefers-reduced-motion: reduce) {
  .node-expand { transition: none; }
  .relation-line { transition: none; }
  .node-focus-layer { backdrop-filter: none; }
}
/* A04: 目标与适用条件 */
.conditions { align-items: stretch; }
.condition-trigger,
.condition-version {
  font: inherit;
  text-align: left;
  cursor: pointer;
}
.condition-trigger:hover,
.condition-version:hover { border-color: #46564e; background: #1f2723; }
.condition-trigger:focus-visible,
.condition-version:focus-visible { outline: 2px solid #d1ff45; outline-offset: 2px; }
.condition-version { display: grid; gap: 1px; min-width: 78px; padding: 7px 11px 8px; border: 1px dashed #3a4a43; border-radius: 4px; background: transparent; color: #929b94; }
.condition-version span { font-size: 12px; }
.condition-version strong { color: #d1ff45; font-size: 13px; font-weight: 600; }

.condition-toast { position: fixed; bottom: 22px; left: 50%; z-index: 70; transform: translateX(-50%); padding: 9px 14px; border: 1px solid #d1ff45; border-radius: 5px; background: #d1ff45; color: #101313; font-size: 13px; font-weight: 600; box-shadow: 0 10px 30px rgba(0, 0, 0, .35); }

.condition-layer { position: fixed; inset: 0; z-index: 65; display: grid; place-items: center; padding: 20px; background: rgba(6, 10, 8, .74); backdrop-filter: blur(3px); animation: condition-fade .18s ease-out both; }
.condition-sheet { position: relative; width: min(520px, 100%); max-height: calc(100vh - 40px); overflow: auto; padding: 22px 24px 20px; border: 1px solid #394740; border-radius: 10px; background: #171c1b; box-shadow: 0 30px 80px rgba(0, 0, 0, .55); animation: condition-rise .24s cubic-bezier(.2, .8, .2, 1) both; }
.condition-sheet:focus { outline: none; }
.condition-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
.condition-eyebrow { margin: 0; color: #929b94; font-family: 'DM Mono', monospace; font-size: 10px; letter-spacing: .12em; text-transform: uppercase; }
.condition-head h2 { margin: 6px 0 0; color: #e9e8de; font-size: 21px; line-height: 1.3; }
.condition-close { flex: none; width: 30px; height: 30px; padding: 0; border: 1px solid #37443e; border-radius: 4px; background: transparent; color: #e9e8de; font-size: 18px; line-height: 1; cursor: pointer; }
.condition-close:hover { background: #1f2723; }
.condition-goal { display: grid; gap: 4px; margin: 16px 0 0; padding: 11px 13px; border-left: 2px solid #adadff; background: #141a18; }
.condition-goal span { color: #929b94; font-size: 11px; }
.condition-goal strong { color: #e9e8de; font-size: 14px; font-weight: 600; line-height: 1.45; }
.condition-goal em { color: #7c877f; font-size: 11px; font-style: normal; line-height: 1.5; }
.condition-form { display: grid; gap: 14px; margin-top: 18px; }
.condition-field { display: grid; gap: 6px; }
.condition-field label { color: #929b94; font-size: 12px; }
.condition-label-row { display: flex; align-items: center; gap: 6px; }
.condition-flag { padding: 1px 6px; border: 1px solid #6a4b2e; border-radius: 2px; color: #e3c46a; font-size: 10px; letter-spacing: .08em; }
.condition-conflict { display: grid; gap: 4px; padding: 8px 10px; border: 1px solid #5d4529; border-left: 2px solid #e3c46a; border-radius: 3px; background: #241d14; }
.condition-conflict-line { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px; margin: 0; color: #c8c1b2; font-size: 12px; line-height: 1.5; }
.condition-conflict-line span { color: #8f8674; }
.condition-conflict-line strong { color: #f2ede0; font-weight: 600; }
.condition-adopt { margin-left: auto; padding: 2px 8px; border: 1px solid #6a4b2e; border-radius: 2px; background: transparent; color: #e3c46a; font-size: 11px; cursor: pointer; }
.condition-adopt:hover { background: #2f2617; }
.condition-adopt:focus-visible { outline: none; border-color: #d1ff45; box-shadow: 0 0 0 1px #d1ff45; }
.condition-field input { height: 38px; padding: 0 11px; border: 1px solid #37443e; border-radius: 5px; background: #101413; color: #e9e8de; font: inherit; font-size: 14px; }
.condition-field input::placeholder { color: #6b7a72; }
.condition-field input:focus-visible { outline: none; border-color: #d1ff45; box-shadow: 0 0 0 1px #d1ff45; }
.condition-suggestions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 2px; }
.condition-suggestion { padding: 4px 10px; border: 1px solid #303a36; border-radius: 999px; background: transparent; color: #929b94; font: inherit; font-size: 12px; cursor: pointer; }
.condition-suggestion:hover:not(:disabled) { border-color: #4d5f56; color: #e9e8de; }
.condition-suggestion.active { border-color: #d1ff45; background: rgba(209, 255, 69, .08); color: #d1ff45; }
.condition-suggestion.is-server { border-style: dashed; border-color: #e3c46a; }
.condition-suggestion:focus-visible { outline: 2px solid #d1ff45; outline-offset: 1px; }
.condition-suggestion:disabled { opacity: .5; cursor: not-allowed; }
.condition-hint { margin: 0; color: #7c877f; font-size: 12px; line-height: 1.55; }
.condition-error { margin: 0; padding: 8px 10px; border: 1px solid #7a3a33; border-radius: 4px; background: #2a1715; color: #ff977c; font-size: 12px; line-height: 1.5; }
.condition-foot { display: flex; align-items: center; gap: 10px; margin-top: 4px; padding-top: 14px; border-top: 1px solid #2b3631; }
.condition-adopted { margin-right: auto; color: #929b94; font-size: 12px; font-variant-numeric: tabular-nums; }
.condition-cancel, .condition-submit { min-height: 36px; padding: 0 14px; border-radius: 5px; font: inherit; font-size: 13px; cursor: pointer; }
.condition-cancel { border: 1px solid #37443e; background: transparent; color: #e9e8de; }
.condition-cancel:hover:not(:disabled) { background: #1f2723; }
.condition-submit { border: 1px solid #d1ff45; background: #d1ff45; color: #101313; font-weight: 600; }
.condition-submit:hover:not(:disabled) { background: #bde63a; }
.condition-submit:disabled { border-color: #37443e; background: transparent; color: #7c877f; cursor: not-allowed; }
.condition-cancel:disabled { opacity: .55; cursor: not-allowed; }

@keyframes condition-fade { from { opacity: 0; } to { opacity: 1; } }
@keyframes condition-rise { from { opacity: 0; transform: translateY(12px) scale(.985); } to { opacity: 1; transform: none; } }

@media (max-width: 700px) {
  .condition-layer { padding: 12px; }
  .condition-sheet { padding: 18px 16px 16px; }
  .condition-head h2 { font-size: 18px; }
  .condition-foot { flex-wrap: wrap; }
  .condition-adopted { flex-basis: 100%; margin-right: 0; }
  .condition-cancel, .condition-submit { flex: 1; }
  .condition-toast { right: 12px; bottom: 12px; left: 12px; transform: none; text-align: center; }
}

@media (prefers-reduced-motion: reduce) {
  .condition-layer, .condition-sheet { animation: none; }
}

/* A05 · node-scoped dialogue. The reply sits under the evidence it cites. */
.dialogue-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid #2b3731;
}

.dialogue-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}

.dialogue-heading h3 {
  margin: 0;
  color: #e9e8de;
  font-size: 13px;
  font-weight: 600;
}

.dialogue-heading span {
  color: #7c877f;
  font-size: 11px;
  font-variant-numeric: tabular-nums;
}

.dialogue-history {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.dialogue-turn {
  padding-left: 10px;
  border-left: 2px solid #33423b;
}

.dialogue-question {
  margin: 0 0 4px;
  color: #9fb0a6;
  font-size: 12px;
  line-height: 1.5;
}

.dialogue-question::before {
  content: '你 · ';
  color: #6f7d76;
}

.dialogue-reply {
  margin: 0;
  color: #e9e8de;
  font-size: 12.5px;
  line-height: 1.65;
}

.dialogue-meta {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin: 6px 0 0;
  color: #7c877f;
  font-size: 11px;
}

.dialogue-intent {
  padding: 1px 6px;
  border: 1px solid #3a4740;
  border-radius: 999px;
  color: #9fb0a6;
}

.dialogue-intent.intent-explain { border-color: #35604f; color: #6ed4bc; }
.dialogue-intent.intent-compare { border-color: #41406b; color: #adadff; }
.dialogue-intent.intent-research { border-color: #6b4136; color: #ff977c; }

.dialogue-citations {
  display: flex;
  flex-direction: column;
  gap: 4px;
  margin-top: 7px;
}

.dialogue-citation {
  display: flex;
  flex-direction: column;
  gap: 2px;
  padding: 5px 7px;
  border: 1px solid #2f3b35;
  border-radius: 5px;
  background: #151a18;
  color: #9fb0a6;
  font: inherit;
  font-size: 11px;
  line-height: 1.5;
  text-align: left;
  cursor: pointer;
}

.dialogue-citation:hover { border-color: #4b6b5c; background: #18201d; }
.dialogue-citation:focus-visible { outline: 2px solid #d1ff45; outline-offset: 1px; }

.citation-source { color: #6ed4bc; }

.citation-quote { color: #c3cec7; }

.dialogue-goal {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
  margin: 7px 0 0;
  color: #e3c46a;
  font-size: 11.5px;
  line-height: 1.5;
}

.dialogue-goal-button {
  padding: 2px 8px;
  border: 1px solid #4a4a33;
  border-radius: 4px;
  background: transparent;
  color: #8c8a6a;
  font: inherit;
  font-size: 11px;
  cursor: not-allowed;
}

.dialogue-form {
  display: flex;
  gap: 6px;
}

.dialogue-form input {
  flex: 1;
  min-width: 0;
  height: 32px;
  padding: 0 9px;
  border: 1px solid #3a4a43;
  border-radius: 5px;
  background: #121716;
  color: #e9e8de;
  font: inherit;
  font-size: 12px;
}

.dialogue-form input::placeholder { color: #6f7d76; }
.dialogue-form input:focus-visible { outline: 2px solid #6ed4bc; outline-offset: 1px; }

.dialogue-form button {
  height: 32px;
  padding: 0 12px;
  border: 1px solid #d1ff45;
  border-radius: 5px;
  background: #d1ff45;
  color: #101313;
  font: inherit;
  font-size: 12px;
  font-weight: 600;
  cursor: pointer;
}

.dialogue-form button:hover:not(:disabled) { background: #bde63a; }
.dialogue-form button:disabled { border-color: #37443e; background: transparent; color: #7c877f; cursor: not-allowed; }

.dialogue-status { margin: 0; color: #9fb0a6; font-size: 11.5px; }
.dialogue-error { margin: 0; color: #ff977c; font-size: 11.5px; line-height: 1.5; }
.dialogue-hint { margin: 0; color: #6f7d76; font-size: 11px; line-height: 1.5; }

.source-card.is-highlighted {
  outline: 2px solid #6ed4bc;
  outline-offset: 1px;
}

@media (max-height: 800px) {
  .detail-panel { padding-bottom: 14px; }
}

@media (max-width: 700px) {
  .dialogue-section { margin-top: 12px; }
  .dialogue-footer { margin-top: 10px; padding-top: 10px; border-top: 1px solid #2a3531; }
}

/* On desktop the aside keeps a fixed footer for the composer; only the body
   scrolls, so the input stays reachable while reading a long answer. */
@media (min-width: 701px) {
  .detail-panel {
    display: flex;
    flex-direction: column;
    overflow: hidden;
  }
  .detail-scroll {
    flex: 1 1 auto;
    min-height: 0;
    overflow-y: auto;
    scrollbar-width: thin;
    scrollbar-color: #3d4a45 transparent;
  }
  .detail-scroll::-webkit-scrollbar { width: 8px; }
  .detail-scroll::-webkit-scrollbar-track { background: transparent; }
  .detail-scroll::-webkit-scrollbar-thumb { background: #3d4a45; border-radius: 4px; }
  .source-section { flex: none; overflow: visible; padding-right: 0; }
  .dialogue-footer {
    flex: none;
    padding: 10px 0 2px;
    border-top: 1px solid #2a3531;
    background: var(--surface);
  }
}
/* A07: incremental updates. The server delta is not available yet, so ids are
   compared on the client; highlights clear on their own and never move a card. */
.delta-strip {
  display: flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
  margin: 2px 0 10px;
  padding: 7px 10px;
  border: 1px solid #d1ff45;
  background: #d1ff4514;
  color: #e9e8de;
  font-size: 12px;
}
.delta-badge { padding: 1px 6px; background: #d1ff45; color: #101313; font-weight: 700; letter-spacing: 0.08em; }
.delta-reason { color: #9aa8a0; }
.delta-reason::before { content: '·'; margin-right: 6px; }
.delta-dismiss { margin-left: auto; padding: 0 4px; border: 0; background: none; color: #9aa8a0; font-size: 15px; line-height: 1; cursor: pointer; }
.delta-dismiss:hover { color: #e9e8de; }

.node-shell.is-new .map-node { outline: 2px solid #d1ff45; outline-offset: 3px; animation: deposit-pulse 1.4s ease-out 1; }
.node-new { position: absolute; top: 5px; right: 30px; z-index: 4; padding: 1px 5px; background: #d1ff45; color: #101313; font-size: 10px; font-weight: 700; letter-spacing: 0.1em; pointer-events: none; }
.relation-line.is-new { stroke-width: 3.2; filter: drop-shadow(0 0 3px currentColor); animation: edge-pulse 1.6s ease-out 1; }
.source-card.is-new { border-left-color: #d1ff45; box-shadow: inset 3px 0 0 #d1ff45; }

.sim-research { align-self: flex-start; margin: 6px 0 2px; padding: 5px 10px; border: 1px dashed #55635d; background: transparent; color: #cfd8d0; font: inherit; font-size: 12px; cursor: pointer; }
.sim-research:hover:not(:disabled) { border-color: #d1ff45; color: #d1ff45; }
.sim-research:disabled { opacity: 0.55; cursor: progress; }
.sim-note { margin: 0 0 4px; color: #7f8c85; font-size: 11px; }

@keyframes deposit-pulse {
  0% { outline-color: #d1ff4500; }
  30% { outline-color: #d1ff45; }
  100% { outline-color: #d1ff45; }
}

@keyframes edge-pulse {
  0% { opacity: 0.2; }
  40% { opacity: 1; }
  100% { opacity: 1; }
}

@media (prefers-reduced-motion: reduce) {
  .node-shell.is-new .map-node,
  .relation-line.is-new { animation: none; }
}
/* A06 — task panel: honest progress, result, failure and stop confirmation */
.task-panel { justify-content: flex-start; gap: 8px; }
.task-panel .conversation-form { margin-top: auto; }
.task-elapsed { color: #929b94; font-variant-numeric: tabular-nums; }
.task-progress { display: flex; flex-direction: column; gap: 6px; }
.task-progress-head { display: flex; justify-content: space-between; gap: 12px; color: #aab2aa; font-size: 11px; }
.task-bar { position: relative; height: 4px; margin-top: 4px; overflow: hidden; background: #232b27; }
.task-bar i { display: block; height: 100%; background: #d1ff45; transition: width .3s ease; }
.task-bar.is-indeterminate { background-image: linear-gradient(90deg, transparent 45%, #d1ff45 50%, transparent 55%); background-size: 300% 100%; animation: task-bar-run 1.6s linear infinite; }
.task-bar.is-indeterminate i { display: none; }
@keyframes task-bar-run { from { background-position: 100% 0; } to { background-position: 0% 0; } }
.task-progress-text { margin: 0; color: #e9e8de; font-size: 12px; line-height: 1.5; }
.task-hint, .task-form-note { margin: 0; color: #929b94; font-size: 11px; line-height: 1.5; }
.task-result-main { margin: 0; color: #e9e8de; font-size: 12px; line-height: 1.6; }
.task-result-main b { color: #d1ff45; font-weight: 600; }
.task-review { margin-top: 2px; color: #aab2aa; font-size: 11px; line-height: 1.55; }
.task-review summary { color: #cfd8d0; cursor: pointer; }
.task-review ul { margin: 7px 0 0; padding-left: 17px; }
.task-review li + li { margin-top: 5px; }
.task-failure-title { margin: 0; color: #ff735e; font-size: 12px; font-weight: 600; }
.task-retry { align-self: flex-start; margin-top: 2px; padding: 5px 10px; border: 1px solid #55635d; background: transparent; color: #cfd8d0; font: inherit; font-size: 12px; cursor: pointer; }
.task-proactive { display: grid; gap: 4px; justify-items: start; }
.task-retry:hover:not(:disabled) { border-color: #d1ff45; color: #d1ff45; }
.task-retry:disabled { opacity: .55; cursor: not-allowed; }
.task-confirm { padding: 9px 11px; border: 1px solid #6b5a2a; background: #241f14; }
.task-confirm p { margin: 0 0 8px; color: #e3c46a; font-size: 12px; line-height: 1.5; }
.task-confirm-actions { display: flex; gap: 8px; }
.task-confirm-actions button { padding: 5px 12px; border: 1px solid #55635d; background: transparent; color: #e9e8de; font: inherit; font-size: 12px; cursor: pointer; }
.task-confirm-actions button:first-child { border-color: #ff735e; color: #ff735e; }
.task-confirm-actions button:focus-visible, .task-retry:focus-visible { outline: 2px solid #d1ff45; outline-offset: 2px; }
@media (prefers-reduced-motion: reduce) { .task-bar { animation: none; background-position: 50% 0; } }
.state-eyebrow { margin: 0 0 6px; font-size: 11px; letter-spacing: .12em; text-transform: uppercase; color: #7c877f; }
.state-screen h1 { color: #e9e8de; }
.state-screen p { color: #929b94; }
.state-primary-link { display: inline-flex; align-items: center; padding: 8px 13px; border: 1px solid #d1ff45; border-radius: 4px; background: #d1ff45; color: #171b13 !important; font-size: 13px; font-weight: 700; text-decoration: none; }
.state-secondary-link { display: inline-flex; align-items: center; padding: 8px 13px; border: 1px solid #3d4a45; border-radius: 4px; color: #e9e8de !important; font-size: 13px; text-decoration: none; }
.state-secondary-link:hover { border-color: #d1ff45; color: #d1ff45 !important; }
.state-hint { color: #929b94; font-size: 13px; line-height: 1.7; margin: 0 0 16px; }
.state-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 12px; }
.state-actions a { color: #d1ff45; font-size: 13px; }
.retry-countdown { color: #171b13; opacity: .7; font-variant-numeric: tabular-nums; }
.state-skeleton { margin-top: 22px; display: grid; gap: 10px; }
.skeleton-line, .skeleton-block { display: block; border-radius: 6px; background: linear-gradient(90deg, #1c2320 0%, #26302b 50%, #1c2320 100%); background-size: 200% 100%; animation: skeleton-sweep 1.4s ease-in-out infinite; }
.skeleton-line { height: 12px; }
.skeleton-line.is-short { width: 46%; }
.skeleton-block { height: 180px; }
@keyframes skeleton-sweep { from { background-position: 120% 0; } to { background-position: -20% 0; } }
.connection-banner { display: flex; align-items: center; gap: 10px; margin: 0 32px 12px; padding: 9px 12px; border: 1px solid #3d4a45; border-radius: 6px; background: #1b2320; color: #cfd6d0; font-size: 12px; }
.connection-dot { width: 7px; height: 7px; flex: none; border-radius: 50%; background: #e3c46a; }
.connection-dot.is-offline { background: #ff977c; }
.connection-text { flex: 1 1 auto; }
.connection-time { color: #7c877f; font-variant-numeric: tabular-nums; }
.banner-action { padding: 4px 9px; border: 1px solid #3d4a45; border-radius: 4px; background: transparent; color: #e9e8de; font-size: 12px; cursor: pointer; }
.banner-action:hover { border-color: #d1ff45; color: #d1ff45; }
.leave-confirm { margin: 0 32px 12px; padding: 12px 14px; border: 1px solid #e3c46a; border-radius: 6px; background: #241f12; color: #f0e2c0; }
.leave-confirm p { margin: 0 0 10px; font-size: 13px; line-height: 1.6; }
.leave-confirm-actions { display: flex; align-items: center; gap: 10px; }
.map-empty { margin: 24px 22px; padding: 36px 24px; border: 1px dashed #3d4a45; border-radius: 8px; background: #161c19; }
.map-empty-eyebrow { margin: 0 0 8px; font-size: 11px; letter-spacing: .12em; color: #7c877f; }
.map-empty h2 { margin: 0 0 8px; font-size: 17px; color: #e9e8de; }
.map-empty p { margin: 0 0 16px; color: #929b94; font-size: 13px; line-height: 1.7; }
.map-empty-actions { display: flex; align-items: center; gap: 14px; }
.map-empty-actions a { color: #d1ff45; font-size: 13px; }
@media (max-width: 700px) {
  .connection-banner, .leave-confirm { margin: 0 14px 10px; }
  .map-empty { margin: 16px 14px; padding: 26px 18px; }
}
@media (prefers-reduced-motion: reduce) {
  .skeleton-line, .skeleton-block { animation: none; }
}
@media (max-width: 700px) {
  .question-bar { flex-direction: column; align-items: stretch; gap: 12px; }
  .question-editor { width: 100%; min-width: 0; }
  .question-form { align-items: stretch; }
  .question-form input { width: 100%; font-size: 20px; }
  .question-form button { align-self: flex-start; }
}
.next-steps { margin-top: 14px; padding: 14px 18px 16px; border: 1px solid #2a3531; background: var(--surface); }
.next-steps-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.next-steps-heading h2 { margin: 0; font-size: 15px; }
.next-steps-heading span { color: #6f7a72; font-size: 11px; }
.next-steps-rail { display: flex; flex-wrap: wrap; gap: 10px; }
.next-card { display: flex; flex: 1 1 280px; max-width: 420px; flex-direction: column; gap: 7px; padding: 12px 14px; border: 1px solid #2f3b36; border-left: 2px solid #3d4a45; background: #151a18; }
.next-card-follow-up { border-left-color: #6ed4bc; }
.next-card-condition { border-left-color: #e3c46a; }
.next-card-discovery { border-left-color: #d1ff45; }
.next-card-head { display: flex; align-items: center; justify-content: space-between; }
.next-card-eyebrow { color: #7c877f; font-family: 'DM Mono', monospace; font-size: 10.5px; letter-spacing: .1em; }
.next-card-dismiss { border: 0; background: transparent; color: #6b756e; font-size: 14px; line-height: 1; cursor: pointer; }
.next-card-dismiss:hover { color: #e9e8de; }
.next-card-title { margin: 0; font-size: 13.5px; line-height: 1.45; }
.next-card-body { margin: 0; color: #929b94; font-size: 12px; line-height: 1.65; }
.next-card-actions { display: flex; flex-wrap: wrap; gap: 6px; margin-top: auto; padding-top: 4px; }
.next-card-action { padding: 5px 10px; border: 1px solid #3d4a45; border-radius: 3px; background: transparent; color: #e9e8de; font: inherit; font-size: 12px; cursor: pointer; }
.next-card-action:hover { border-color: #d1ff45; color: #d1ff45; }
.next-card-action-conditions { border-color: #4a4430; color: #e3c46a; }
.next-card-action-conditions:hover { border-color: #e3c46a; color: #e3c46a; }
@media (max-width: 700px) {
  .next-steps { margin: 12px 0 0; padding: 12px 14px 14px; }
  .next-steps-rail { display: grid; grid-template-columns: minmax(0, 1fr); }
  .next-steps-heading span { display: none; }
}
.relation-hit { fill: none; stroke: transparent; stroke-width: 16; pointer-events: stroke; cursor: pointer; }
.relation-hit:focus-visible { stroke: rgba(209, 255, 69, .28); outline: none; }
.relation-hit.active { stroke: rgba(209, 255, 69, .16); }
.node-shell.is-edge-active .map-node { box-shadow: 0 0 0 2px #d1ff45; }
.edge-caption { color: #d1ff45; }

/* B1/B5/B7: name the three inputs by intent and explain the side effects. */
.panel-sub { margin-left: 8px; color: #7c877f; font-size: 11px; font-weight: 400; }
.question-progress { display: flex; flex-wrap: wrap; gap: 8px; margin: 8px 0 0; color: #d1ff45; font-size: 12px; }
.question-progress span { color: #7c877f; }
.regen-notice { margin-top: 10px; padding: 10px 12px; border: 1px solid #4a4430; background: #1d1b11; }
.regen-notice p { margin: 0 0 8px; color: #e3c46a; font-size: 12.5px; }
.regen-actions { display: flex; flex-wrap: wrap; gap: 8px; }
.regen-actions button { font-size: 12px; }
.local-messages.is-expanded { max-height: 190px; }
.local-messages-toggle { margin-top: 2px; padding: 0; border: 0; background: transparent; color: #9fb4c7; font: inherit; font-size: 11px; text-decoration: underline; cursor: pointer; }
.local-messages-toggle:hover { color: #d1ff45; }
.dialogue-retry { display: inline-block; margin-left: 8px; padding: 2px 7px; border: 1px solid #6b4a3f; border-radius: 3px; background: transparent; color: #ff977c; font: inherit; font-size: 11px; cursor: pointer; }
.dialogue-retry:hover { border-color: #ff977c; }

/* B4: a 1px dashed border snaps badly under fractional zoom; use a solid edge
   plus an inset ring so the block keeps the same visual weight at any scale. */
.condition-version { border: 1px solid #3a4a43; box-shadow: inset 0 0 0 1px #2a3531; }
.condition-suggestion.is-server { border-style: solid; border-color: #e3c46a; box-shadow: inset 0 0 0 1px rgba(227, 196, 106, .32); }

/* B8: fold an over-long single column instead of scrolling past card after card. */
.layer-fold-bar { display: flex; justify-content: center; gap: 8px; padding: 6px 12px; border-top: 1px solid #2a3531; background: var(--surface); }
.layer-more { position: static; transform: none; pointer-events: auto; padding: 5px 10px; border: 1px solid #4a5a52; border-radius: 3px; background: #151a18; color: #9fb4c7; font: inherit; font-size: 11.5px; cursor: pointer; }
.layer-more:hover { border-color: #d1ff45; color: #d1ff45; }
.layer-reset { margin: 6px 0 0; padding: 0; border: 0; background: transparent; color: #9fb4c7; font: inherit; font-size: 11.5px; text-decoration: underline; cursor: pointer; }
.layer-reset:hover { color: #d1ff45; }

/* B9: round badges + explicit re-organise (never automatic). */
.node-round { display: inline-block; margin-right: 6px; padding: 0 4px; border: 1px solid #3d4a45; background: #101313; color: #9fb4c7; font-size: 10px; letter-spacing: .04em; }
.round-tool { width: auto !important; padding: 0 8px !important; font-size: 11.5px !important; color: #9fb4c7 !important; }
.round-tool:hover:not(:disabled) { color: #d1ff45 !important; border-color: #d1ff45 !important; }
/* A11: first-run tour, entry button and one-time bubble. */
.tour-entry { white-space: nowrap; }
.tour-bubble { position: fixed; top: 58px; left: 50%; transform: translateX(-50%); z-index: 55; width: 264px; padding: 12px 14px; border: 1px solid #d1ff45; background: #151a18; box-shadow: 4px 4px 0 rgba(209, 255, 69, .18); }
.tour-bubble p { margin: 0 0 10px; font-size: 12.5px; line-height: 1.7; color: #c9d1c7; }
.tour-bubble-actions { display: flex; gap: 8px; }
.tour-bubble-actions .primary-button { padding: 5px 10px; font-size: 12px; }
.tour-bubble-actions .quiet-button { padding: 5px 10px; font-size: 12px; }
.tour-wrap { position: fixed; inset: 0; z-index: 90; }
.tour-layer { position: fixed; inset: 0; }
.tour-hole { position: fixed; border-radius: 12px; outline: 1px solid rgba(209, 255, 69, .8); box-shadow: 0 0 0 9999px rgba(4, 8, 7, .72); pointer-events: none; transition: left .18s ease, top .18s ease, width .18s ease, height .18s ease; }
.tour-card { position: fixed; width: 340px; max-height: calc(100vh - 32px); overflow-y: auto; padding: 15px 17px 13px; border: 1px solid #d1ff45; background: #131917; box-shadow: 6px 6px 0 rgba(209, 255, 69, .16); scrollbar-width: thin; scrollbar-color: #3d4a45 transparent; }
.tour-card:focus, .tour-card:focus-visible { outline: none; }
.tour-card.is-center { left: 50%; top: 50%; transform: translate(-50%, -50%); }
.tour-head { display: flex; align-items: center; justify-content: space-between; margin-bottom: 10px; }
.tour-progress { font-family: 'DM Mono', monospace; font-size: 10.5px; letter-spacing: .08em; color: #929b94; text-transform: uppercase; }
.tour-close { padding: 3px 8px; border: 1px solid #3d4a45; background: transparent; color: #9fb4c7; font: inherit; font-size: 11px; line-height: 1.2; cursor: pointer; }
.tour-dots { display: flex; gap: 6px; margin: 0 0 12px; }
.tour-dot { width: 22px; height: 4px; padding: 0; border: 0; background: #2f3a35; cursor: pointer; }
.tour-dot:hover { background: #4d5f56; }
.tour-dot.is-current { background: #d1ff45; }
.tour-close:hover { border-color: #d1ff45; color: #d1ff45; }
.tour-title { margin: 0 0 8px; font-size: 17px; line-height: 1.45; color: #e9e8de; }
.tour-body { margin: 0 0 14px; font-size: 12.8px; line-height: 1.75; color: #c9d1c7; }
.tour-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.tour-actions .quiet-button { padding: 6px 11px; font-size: 12px; }
.tour-next { margin-left: auto; padding: 6px 12px; font-size: 12px; }
.tour-hint { margin: 10px 0 0; font-size: 11px; line-height: 1.6; color: #7c877f; }
@media (max-width: 700px) {
  .tour-card { left: 12px; right: 12px; top: auto; bottom: 12px; width: auto; transform: none; max-height: 52vh; }
  .tour-card.is-center { left: 12px; top: auto; bottom: 12px; transform: none; }
  .tour-bubble { left: 14px; right: 14px; width: auto; transform: none; }
}
@media (prefers-reduced-motion: reduce) {
  .tour-hole { transition: none; }
}

/* After the tour: send the eye back to the question box. */
.question-editor.is-tour-target .question-form {
  border-radius: 6px;
  box-shadow: 0 0 0 2px #d1ff45, 0 0 26px rgba(209, 255, 69, .22);
  animation: tour-target-pulse 1.3s ease-out 2;
}
.question-editor.is-tour-target > label { color: #d1ff45; }
.question-editor.is-tour-target #question { background: #1a2218; }
@keyframes tour-target-pulse {
  0% { box-shadow: 0 0 0 2px rgba(209, 255, 69, .9), 0 0 0 0 rgba(209, 255, 69, .28); }
  70% { box-shadow: 0 0 0 2px rgba(209, 255, 69, .55), 0 0 0 10px rgba(209, 255, 69, 0); }
  100% { box-shadow: 0 0 0 2px #d1ff45, 0 0 26px rgba(209, 255, 69, .22); }
}
@media (prefers-reduced-motion: reduce) {
  .question-editor.is-tour-target .question-form { animation: none; }
}

/* Compact condition summary: one pill replaces the three cards, so the map stays the visual anchor. */
.condition-summary { display: inline-flex; align-items: center; gap: 8px; max-width: min(420px, 58vw); padding: 6px 11px; border: 1px solid #303a36; border-radius: 999px; background: #151b18; color: #c9d3cb; font: inherit; font-size: 12px; line-height: 1.2; cursor: pointer; }
.condition-summary:hover { border-color: #46564e; background: #1b2320; }
.condition-summary:focus-visible { outline: 2px solid #d1ff45; outline-offset: 2px; }
.condition-summary:disabled { opacity: .6; cursor: not-allowed; }
.condition-summary .condition-version { display: inline; padding: 0; border: 0; background: none; box-shadow: none; color: #d1ff45; font-size: 11px; font-weight: 600; white-space: nowrap; }
.condition-summary .condition-values { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: #929b94; }
.condition-summary .condition-caret { color: #6f7a72; font-size: 10px; }
.condition-hint { margin: 0 0 14px; font-size: 12px; line-height: 1.5; color: #7c877f; }
@media (max-width: 700px) {
  .condition-summary { width: 100%; max-width: none; justify-content: space-between; }
  .condition-hint { font-size: 11px; }
}

/* Search-style question field: one rounded input, Enter submits. */
.question-form { display: flex; align-items: center; gap: 8px; width: 100%; margin-top: 8px; padding: 4px 6px 4px 12px; border: 1px solid #303a36; border-radius: 8px; background: #151b18; transition: border-color .15s, box-shadow .15s; }
.question-form:focus-within { border-color: #d1ff45; box-shadow: 0 0 0 3px rgba(209, 255, 69, .12); }
@supports (corner-shape: squircle) {
  .question-form { corner-shape: squircle; }
  .question-go { corner-shape: squircle; }
}
.question-form input { flex: 1; min-width: 0; padding: 8px 0; border: 0 !important; background: transparent !important; color: var(--ink); font-size: 20px; font-weight: 500; }
.question-form input:focus-visible { outline: none; border: 0 !important; }
.question-search-icon { display: inline-flex; color: #6f7a72; }
.question-search-icon svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 1.6; stroke-linecap: round; }
.question-go { display: inline-grid; place-items: center; width: 32px; height: 32px; border: 0; border-radius: 6px; background: #d1ff45; color: #171b13; cursor: pointer; }
.question-go svg { width: 16px; height: 16px; fill: none; stroke: currentColor; stroke-width: 1.8; stroke-linecap: round; stroke-linejoin: round; }
.question-go:disabled { background: #2a3531; color: #6f7a72; cursor: not-allowed; }
.question-go:focus-visible { outline: 2px solid #d1ff45; outline-offset: 2px; }
.question-entry-hint { margin: 8px 0 0; font-size: 11px; line-height: 1.5; color: #6f7a72; }
.question-notice { color: #a9b3ab; }
.question-entry-hint kbd { padding: 1px 5px; border: 1px solid #394740; border-radius: 3px; font-family: 'DM Mono', monospace; font-size: 10px; color: #929b94; }
.topbar-actions { gap: 10px; }
.topbar .conditions-block { margin: 0; }
.topbar .condition-summary { max-width: min(320px, 34vw); padding: 5px 10px; font-size: 11px; }
@media (max-width: 700px) {
  .brand small { display: none; }
  .brand { gap: 6px; font-size: 16px; }
  .brand-icon { width: 34px; height: 34px; }
  .topbar-actions { gap: 6px; }
  .topbar-actions .quiet-button { padding: 4px 5px; font-size: 11px; white-space: nowrap; }
  .question-form { flex-direction: row; align-items: center; width: 100%; padding: 3px 4px 3px 10px; }
  .question-form input { width: auto; flex: 1; padding: 7px 0; font-size: 15px; }
  .question-search-icon svg { width: 14px; height: 14px; }
  .question-go { width: 30px; height: 30px; }
  .question-entry-hint { font-size: 10px; }
  .topbar .condition-summary { padding: 3px 6px; font-size: 10px; gap: 4px; }
  .topbar .condition-summary .condition-values,
  .topbar .condition-summary .condition-caret { display: none; }
}

.empty-start { max-width: 760px; margin: 36px 0 0; padding: 28px 30px 30px; border: 1px solid #2a3531; border-radius: 12px; background: #121816; }
.empty-eyebrow { margin: 0 0 8px; font-size: 11px; letter-spacing: .14em; color: #7c877f; text-transform: uppercase; }
.empty-start h1 { margin: 0 0 10px; font-size: 26px; line-height: 1.3; color: #e9e8de; }
.empty-lead { margin: 0 0 22px; max-width: 560px; font-size: 14px; line-height: 1.75; color: #a9b3ab; }
.empty-examples p { margin: 0 0 10px; font-size: 12px; color: #7c877f; }
.empty-example { display: block; margin: 0 0 8px; padding: 9px 12px; width: 100%; text-align: left; border: 1px solid #2f3a35; border-radius: 8px; background: #171e1b; color: #d8d7cd; font: inherit; font-size: 13px; cursor: pointer; }
.empty-example:hover { border-color: #d1ff45; color: #e9e8de; }
.empty-example:disabled { cursor: default; opacity: .5; }
.empty-example:disabled:hover { border-color: #2f3a35; color: #d8d7cd; }
.empty-note { margin: 18px 0 0; font-size: 11px; color: #6f7a72; }
@media (max-width: 700px) {
  .empty-start { margin-top: 20px; padding: 22px 18px 24px; }
  .empty-start h1 { font-size: 22px; }
}
</style>
