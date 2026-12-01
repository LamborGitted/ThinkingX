import { describe, expect, it } from 'vitest'
import {
  NODE_CENTER,
  NODE_GAP,
  canvasHeightFor,
  clampZoom,
  fitZoom,
  descendantsOf,
  edgePath,
  hiddenCountFor,
  hiddenNodes,
  layerStackTop,
  mobileSlots,
  placeDesktop,
  spreadFans,
  type EdgeViewInput,
  type GraphEdge,
  type GraphNode,
} from '../src/map/layout'
import { diffGraph } from '../src/map/diff'

const node = (id: string, basis: GraphNode['basis']): GraphNode => ({
  id,
  kind: basis === 'source' ? 'claim' : basis === 'inference' ? 'premise' : 'question',
  text: id,
  basis,
  source_ids: [],
  needs_review: false,
})

const edge = (id: string, origin: string, target: string): GraphEdge => ({
  id,
  origin,
  target,
  kind: 'addresses',
})

const view = (id: string, origin: string, target: string, originY: number, targetY: number): EdgeViewInput => ({
  edge: { origin, target },
  origin: { x: 18, y: originY },
  target: { x: 50, y: targetY },
  originOffset: { x: 0, y: 0 },
  targetOffset: { x: 0, y: 0 },
  fan: 0,
  targetFan: 0,
})

describe('layout slots', () => {
  it('reflows mobile in question → source → inference order', () => {
    const nodes = [node('inference-1', 'inference'), node('source-1', 'source'), node('question-1', 'user_input')]
    const slots = mobileSlots(nodes)
    expect(slots.get('question-1')).toBe(48 + NODE_CENTER)
    expect(slots.get('source-1')).toBe(48 + NODE_CENTER + NODE_GAP)
    expect(slots.get('inference-1')).toBe(48 + NODE_CENTER + NODE_GAP * 2)
  })

  it('keeps desktop slots frozen and appends new nodes below their layer', () => {
    const first = [node('question-1', 'user_input'), node('source-1', 'source')]
    const before = placeDesktop(first, new Map(), false)
    expect(before.get('source-1')).toBe(layerStackTop(1, false) + NODE_CENTER)

    const grown = [...first, node('source-2', 'source')]
    const after = placeDesktop(grown, before, false)
    expect(after.get('source-1')).toBe(before.get('source-1'))
    expect(after.get('source-2')).toBe(before.get('source-1')! + NODE_GAP)
    expect(after.get('question-1')).toBe(before.get('question-1'))
  })

  it('centers a short stack but never above 48px', () => {
    expect(layerStackTop(1, false)).toBe(157)
    expect(layerStackTop(6, false)).toBe(48)
    expect(layerStackTop(1, true)).toBe(172)
  })

  it('grows the stage to the lowest card plus a floor, and never below the minimum', () => {
    expect(canvasHeightFor([], new Map(), false)).toBe(390)
    expect(canvasHeightFor([], new Map(), true)).toBe(420)
    const nodes = [node('a', 'source')]
    expect(canvasHeightFor(nodes, new Map([['a', 400]]), false)).toBe(502)
  })
})

describe('fans', () => {
  it('spreads edges by the other end so they leave in arrival order', () => {
    const views = [
      view('e1', 'q', 's3', 100, 300),
      view('e2', 'q', 's1', 100, 100),
      view('e3', 'q', 's2', 100, 200),
    ]
    const fanned = spreadFans(views)
    const byTarget = Object.fromEntries(fanned.map(item => [item.edge.target, item.fan]))
    expect(byTarget.s1).toBeLessThan(byTarget.s2)
    expect(byTarget.s2).toBeLessThan(byTarget.s3)
    expect(new Set(fanned.map(item => item.fan)).size).toBe(3)
  })

  it('leaves a single edge on the exact center', () => {
    const [only] = spreadFans([view('e1', 'q', 's1', 100, 200)])
    expect(only.fan).toBe(0)
    expect(only.targetFan).toBe(0)
  })
})

describe('lanes', () => {
  it('gives every edge in a shared fan its own corridor lane', () => {
    const views = [
      view('e1', 'q', 's1', 100, 100),
      view('e2', 'q', 's2', 100, 200),
      view('e3', 'q', 's3', 100, 300),
    ]
    const laid = spreadFans(views)
    expect(new Set(laid.map(item => item.lane)).size).toBe(3)
    expect(laid.every(item => Math.abs(item.lane) <= 6)).toBe(true)
  })

  it('shifts the corridor by the lane so parallel edges stop overlapping', () => {
    const base: EdgeViewInput = { ...view('e1', 'q', 's1', 160, 200), lane: 0 }
    const straight = edgePath(base, 1000, { w: 118, h: 39 }, { w: 118, h: 39 })
    const shifted = edgePath({ ...base, lane: 6 }, 1000, { w: 118, h: 39 }, { w: 118, h: 39 })
    expect(straight).not.toBe(shifted)
  })
})

describe('edgePath', () => {
  const half = { w: 118, h: 39 }

  it('routes through the corridor when the columns do not overlap', () => {
    const path = edgePath(view('e1', 'q', 's1', 160, 200), 1000, half, half)
    expect(path).toMatch(/^M \d+(\.\d)? \d+(\.\d)? C /)
    // side exit: x is the card's right edge, not its center
    const startX = Number(path.split(' ')[1])
    expect(startX).toBeCloseTo(180 + 121, 0)
  })

  it('falls back to a vertical curve when cards share a column', () => {
    const vertical: EdgeViewInput = {
      ...view('e1', 'q', 's1', 160, 320),
      origin: { x: 50, y: 160 },
      target: { x: 50, y: 320 },
    }
    const path = edgePath(vertical, 1000, half, half)
    const startY = Number(path.split(' ')[2])
    expect(startY).toBeCloseTo(160 + 39 + 3, 0)
  })

  it('returns an empty path for zero-length edges', () => {
    const same: EdgeViewInput = { ...view('e1', 'q', 'q', 100, 100), target: { x: 18, y: 100 } }
    expect(edgePath(same, 1000, half, half)).toBe('')
  })
})

describe('collapse', () => {
  // Edges point from the supporting node to the node they support: c1 → q1 means
  // "c1 addresses the question", so q1 is the root of that branch.
  const edges = [edge('e1', 'c1', 'q1'), edge('e2', 'p1', 'c1')]

  it('hides the supporters behind a collapsed card', () => {
    const hidden = hiddenNodes(edges, new Set(['c1']))
    expect([...hidden]).toEqual(['p1'])
    expect([...hiddenNodes(edges, new Set(['q1']))].sort()).toEqual(['c1', 'p1'])
  })

  it('keeps a supporter that still points at something outside the fold', () => {
    const shared = [...edges, edge('e3', 'p1', 'q2')]
    const hidden = hiddenNodes(shared, new Set(['q1']))
    // p1 is behind q1 but also supports q2, which stays visible, so p1 must stay.
    expect(hidden.has('p1')).toBe(false)
    expect(hidden.has('c1')).toBe(true)
  })

  it('counts only hidden descendants', () => {
    const hidden = hiddenNodes(edges, new Set(['q1']))
    expect(hiddenCountFor('q1', edges, hidden)).toBe(2)
    expect(hiddenCountFor('c1', edges, hidden)).toBe(1)
    expect(descendantsOf('c1', edges)).toEqual(['p1'])
  })
})

describe('diffGraph', () => {
  const base = {
    id: 'x',
    question: 'q',
    conditions: {},
    condition_version: 1,
    graph_version: 1,
    sources: [],
    nodes: [node('a', 'user_input')],
    edges: [],
    messages: [],
    dialogues: [],
    task: null,
  }

  it('reports added ids and version jumps', () => {
    const next = {
      ...base,
      graph_version: 3,
      nodes: [...base.nodes, node('b', 'source')],
      edges: [{ ...edge('e1', 'b', 'a') }],
    }
    const delta = diffGraph(base as never, next as never)
    expect(delta.addedNodeIds).toEqual(['b'])
    expect(delta.addedEdgeIds).toEqual(['e1'])
    expect(delta.versionJump).toBe(2)
    expect(delta.changed).toBe(true)
  })

  it('ignores a different exploration', () => {
    const delta = diffGraph(base as never, { ...base, id: 'y' } as never)
    expect(delta.changed).toBe(false)
    expect(delta.addedNodeIds).toEqual([])
  })
})

describe('fit zoom', () => {
  it('fits a tall stage by height and never zooms past 100%', () => {
    expect(fitZoom(1000, 1400, 1000, 620)).toBe(0.42)
    expect(fitZoom(1000, 300, 1000, 620)).toBe(0.97)
  })

  it('falls back to 100% when the viewport is not measurable', () => {
    expect(fitZoom(0, 500, 800, 600)).toBe(1)
    expect(fitZoom(800, 500, 0, 600)).toBe(1)
  })

  it('clamps manual zoom into the supported range', () => {
    expect(clampZoom(0.1)).toBe(0.35)
    expect(clampZoom(3)).toBe(1.6)
    expect(clampZoom(1.234)).toBe(1.23)
  })
})

