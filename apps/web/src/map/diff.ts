import type { components } from '../api.generated'

type Exploration = components['schemas']['Exploration']

export interface GraphDelta {
  /** Ids present in the newer snapshot but not in the older one. */
  addedNodeIds: string[]
  addedEdgeIds: string[]
  addedSourceIds: string[]
  /** How many graph versions were crossed; 0 when the graph did not move. */
  versionJump: number
  /** False when the snapshots belong to different explorations (a reload). */
  sameExploration: boolean
  /** True when at least one node, edge, or source appeared. */
  changed: boolean
}

const EMPTY: GraphDelta = {
  addedNodeIds: [],
  addedEdgeIds: [],
  addedSourceIds: [],
  versionJump: 0,
  sameExploration: false,
  changed: false,
}

function added<T extends { id: string }>(before: readonly T[], after: readonly T[]): string[] {
  const known = new Set(before.map(item => item.id))
  return after.filter(item => !known.has(item.id)).map(item => item.id)
}

/**
 * A07 fallback: derive the new part of the map by id, without a server delta.
 * When C ships `Task.result`, swap the callers over to that; the ids line up.
 */
export function diffGraph(previous: Exploration | undefined, next: Exploration): GraphDelta {
  if (!previous || previous.id !== next.id) return EMPTY

  const addedNodeIds = added(previous.nodes, next.nodes)
  const addedEdgeIds = added(previous.edges, next.edges)
  const addedSourceIds = added(previous.sources, next.sources)

  return {
    addedNodeIds,
    addedEdgeIds,
    addedSourceIds,
    versionJump: Math.max(0, next.graph_version - previous.graph_version),
    sameExploration: true,
    changed: addedNodeIds.length + addedEdgeIds.length + addedSourceIds.length > 0,
  }
}
