import type { components } from '../api.generated'

type Exploration = components['schemas']['Exploration']
export type GraphNode = Exploration['nodes'][number]
export type GraphEdge = Exploration['edges'][number]
export type Basis = GraphNode['basis']

export interface Point {
  x: number
  y: number
}

export interface HalfSize {
  w: number
  h: number
}

export interface EdgeViewInput {
  edge: Pick<GraphEdge, 'origin' | 'target'>
  origin: Point
  target: Point
  originOffset: Point
  targetOffset: Point
  fan: number
  targetFan: number
  /** Small lateral offset so edges sharing a corridor run on separate lines. */
  lane?: number
}

export const round = (value: number) => Math.round(value * 10) / 10

/** Card height (76) plus breathing room. */
export const NODE_GAP = 112
export const NODE_CENTER = 38
export const STAGE_MIN_DESKTOP = 390
export const STAGE_MIN_MOBILE = 420
export const STAGE_FLOOR = 102
export const LAYER_ORDER: Basis[] = ['user_input', 'source', 'inference']

/** Smallest zoom we allow when fitting a large graph into the canvas. */
export const FIT_MIN_ZOOM = 0.35
export const MAX_ZOOM = 1.6

export function clampZoom(value: number): number {
  return Math.max(FIT_MIN_ZOOM, Math.min(MAX_ZOOM, Math.round(value * 100) / 100))
}

/**
 * Pick the zoom that shows the whole stage inside the canvas viewport.
 * Never zooms in past 100%: a small graph should stay at its designed size.
 */
export function fitZoom(stageW: number, stageH: number, viewW: number, viewH: number, padding = 28): number {
  if (!stageW || !stageH || !viewW || !viewH) return 1
  const scale = Math.min((viewW - padding) / stageW, (viewH - padding) / stageH)
  return Math.max(FIT_MIN_ZOOM, Math.min(1, Math.round(scale * 100) / 100))
}

export const layerXFor = (mobile: boolean): Record<Basis, number> =>
  mobile
    ? { user_input: 50, source: 50, inference: 50 }
    : { user_input: 18, source: 50, inference: 82 }

/** First card of a column sits here so the stack looks centered on an empty stage. */
export function layerStackTop(count: number, mobile: boolean) {
  const min = mobile ? STAGE_MIN_MOBILE : STAGE_MIN_DESKTOP
  const stack = 76 + Math.max(0, count - 1) * NODE_GAP
  return Math.max(48, (Math.max(min, stack + 96) - stack) / 2)
}

/**
 * Mobile has a single column, so it re-flows every time: question, then sources,
 * then inferences, whatever order the server appended them in.
 */
export function mobileSlots(nodes: readonly GraphNode[]): Map<string, number> {
  const slots = new Map<string, number>()
  let index = 0
  for (const layer of LAYER_ORDER) {
    for (const node of nodes.filter(item => item.basis === layer)) {
      slots.set(node.id, 48 + NODE_CENTER + index * NODE_GAP)
      index += 1
    }
  }
  return slots
}

/**
 * Desktop keeps frozen slots: a node that already has a y never moves, new nodes
 * append below the last placed node of their layer. This is what lets an
 * incremental research pass grow the canvas without shuffling the reading order.
 */
export function placeDesktop(
  nodes: readonly GraphNode[],
  existing: ReadonlyMap<string, number>,
  mobile: boolean,
): Map<string, number> {
  const slots = new Map(existing)
  for (const layer of LAYER_ORDER) {
    const group = nodes.filter(node => node.basis === layer)
    const placed = group.filter(node => slots.has(node.id))
    const top = placed.length ? 0 : layerStackTop(group.length, mobile)
    let last = placed.length
      ? Math.max(...placed.map(node => slots.get(node.id)!))
      : top + NODE_CENTER - NODE_GAP
    for (const node of group) {
      if (slots.has(node.id)) continue
      last += NODE_GAP
      slots.set(node.id, last)
    }
  }
  return slots
}

export function canvasHeightFor(
  nodes: readonly GraphNode[],
  slots: ReadonlyMap<string, number>,
  mobile: boolean,
) {
  const min = mobile ? STAGE_MIN_MOBILE : STAGE_MIN_DESKTOP
  let lowest = 0
  for (const node of nodes) {
    const y = slots.get(node.id)
    if (y !== undefined) lowest = Math.max(lowest, y)
  }
  return Math.max(min, Math.round(lowest + STAGE_FLOOR))
}

/**
 * Edges sharing a card would overlap into one thick trunk. Sort them by where
 * the other end sits and fan the exit/entry points along the card's edge so the
 * lines leave in the same order they arrive and do not cross.
 */
export function spreadFans<T extends EdgeViewInput>(views: readonly T[]): T[] {
  const next = views.map(view => ({ ...view }))
  const spread = (
    list: T[],
    other: (view: T) => Point,
    apply: (view: T, value: number) => void,
  ) => {
    if (list.length < 2) return
    const step = Math.min(22, 56 / list.length)
    const order = [...list].sort((a, b) => other(a).y - other(b).y || other(a).x - other(b).x)
    order.forEach((view, index) => apply(view, (index - (order.length - 1) / 2) * step))
  }

  const byOrigin = new Map<string, T[]>()
  const byTarget = new Map<string, T[]>()
  for (const view of next) {
    byOrigin.set(view.edge.origin, [...(byOrigin.get(view.edge.origin) ?? []), view])
    byTarget.set(view.edge.target, [...(byTarget.get(view.edge.target) ?? []), view])
  }
  for (const list of byOrigin.values()) {
    spread(list, view => view.target, (view, value) => { view.fan = value })
  }
  for (const list of byTarget.values()) {
    spread(list, view => view.origin, (view, value) => { view.targetFan = value })
  }

  // Edges from the same card still share one vertical corridor. Nudge each edge
  // sideways (in the same order as its exit fan) so the corridor reads as lanes
  // instead of one thick cable.
  for (const list of byOrigin.values()) {
    if (list.length < 2) continue
    const step = Math.min(6, 18 / list.length)
    const order = [...list].sort((a, b) => a.target.y - b.target.y || a.target.x - b.target.x)
    order.forEach((view, index) => {
      view.lane = round((index - (order.length - 1) / 2) * step)
    })
  }
  return next
}

export function edgePath(
  view: EdgeViewInput,
  width: number,
  from: HalfSize,
  to: HalfSize,
): string {
  const startX = (view.origin.x / 100) * width + view.originOffset.x
  const startY = view.origin.y + view.originOffset.y
  const endX = (view.target.x / 100) * width + view.targetOffset.x
  const endY = view.target.y + view.targetOffset.y
  const deltaX = endX - startX
  const deltaY = endY - startY

  if (Math.abs(deltaX) < 1 && Math.abs(deltaY) < 1) return ''

  // Route through the vertical corridor between columns instead of sweeping
  // across a neighbouring card. Collinear control points keep same-row edges
  // straight.
  const gapX = Math.abs(deltaX) - (from.w + to.w + 6)
  if (gapX > 0) {
    const direction = Math.sign(deltaX)
    const fromX = startX + direction * (from.w + 3)
    const toX = endX - direction * (to.w + 3)
    const midX = (fromX + toX) / 2 + (view.fan + view.targetFan) / 2 + (view.lane ?? 0)
    const exitY = startY + view.fan
    const entryY = endY + view.targetFan
    return `M ${round(fromX)} ${round(exitY)} C ${round(midX)} ${round(exitY)}, ${round(midX)} ${round(entryY)}, ${round(toX)} ${round(entryY)}`
  }

  const direction = Math.sign(deltaY) || 1
  const fromY = startY + direction * (from.h + 3)
  const toY = endY - direction * (to.h + 3)
  const controlY = (fromY + toY) / 2
  const exitX = startX + view.fan
  const entryX = endX + view.targetFan
  return `M ${round(exitX)} ${round(fromY)} C ${round(exitX)} ${round(controlY)}, ${round(entryX)} ${round(controlY)}, ${round(entryX)} ${round(toY)}`
}

/** Reverse reachability: which nodes sit behind `nodeId` following origin → target. */
export function descendantsOf(
  nodeId: string,
  edges: readonly Pick<GraphEdge, 'origin' | 'target'>[],
  visited = new Set<string>(),
): string[] {
  if (visited.has(nodeId)) return []
  visited.add(nodeId)
  const children = edges
    .filter(edge => edge.target === nodeId)
    .map(edge => edge.origin)
    .filter(childId => !visited.has(childId))
  return children.flatMap(childId => [childId, ...descendantsOf(childId, edges, visited)])
}

/**
 * Collapsing a card hides everything behind it, but a node that still supports
 * something visible outside the folded branch stays on screen: otherwise the
 * remaining edges would dangle.
 */
export function hiddenNodes(
  edges: readonly Pick<GraphEdge, 'origin' | 'target'>[],
  collapsed: ReadonlySet<string>,
): Set<string> {
  if (!collapsed.size) return new Set()
  const hidden = new Set<string>()
  for (const nodeId of collapsed) {
    for (const childId of descendantsOf(nodeId, edges)) hidden.add(childId)
  }

  let changed = true
  while (changed) {
    changed = false
    for (const nodeId of hidden) {
      const rescued = edges.some(edge =>
        edge.origin === nodeId && !hidden.has(edge.target) && !collapsed.has(edge.target),
      )
      if (rescued) {
        hidden.delete(nodeId)
        changed = true
      }
    }
  }
  return hidden
}

export function hiddenCountFor(
  nodeId: string,
  edges: readonly Pick<GraphEdge, 'origin' | 'target'>[],
  hidden: ReadonlySet<string>,
) {
  return descendantsOf(nodeId, edges).filter(childId => hidden.has(childId)).length
}
