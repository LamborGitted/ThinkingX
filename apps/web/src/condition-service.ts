import type { components } from './api.generated'

type Exploration = components['schemas']['Exploration']

/** 服务端条件版本已变化（409）。调用方应提示重新载入，而不是覆盖别人的修改。 */
export class ConditionConflictError extends Error {
  constructor() {
    super('condition version conflict')
    this.name = 'ConditionConflictError'
  }
}

/** 其它提交失败，保留原始状态码方便排查。 */
export class ConditionRequestError extends Error {
  constructor(readonly status: number) {
    super(`condition request failed: ${status}`)
    this.name = 'ConditionRequestError'
  }
}

interface ConditionPayload {
  conditions: Record<string, string>
  base_condition_version: number
}

/**
 * 提交一组新的适用条件。
 *
 * 约定的服务端契约（C05 落地前由离线样例模拟）：
 *   POST /api/v1/explorations/{id}/conditions
 *   body: { conditions, base_condition_version }
 *   200  -> 完整 Exploration（条件与 condition_version 均已更新）
 *   409  -> 版本冲突
 *
 * 返回的永远是以服务端为准的整份快照，界面不自行猜测新版本号。
 */
export async function submitConditions(snapshot: Exploration, conditions: Record<string, string>): Promise<Exploration> {
  const payload: ConditionPayload = { conditions, base_condition_version: snapshot.condition_version }
  if (import.meta.env.MODE === 'fixture') return simulateAdoption(snapshot, payload)
  return postConditions(snapshot.id, payload)
}

async function postConditions(explorationId: string, payload: ConditionPayload): Promise<Exploration> {
  const response = await fetch(`/api/v1/explorations/${encodeURIComponent(explorationId)}/conditions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })
  if (response.status === 409) throw new ConditionConflictError()
  if (!response.ok) throw new ConditionRequestError(response.status)
  return (await response.json()) as Exploration
}

/**
 * 离线样例没有服务端，这里按同一套语义模拟“采用”：版本 +1、任务同步版本、其余快照不变。
 * 只用于 fixture 模式；后端接口接入后这条分支不再触发。
 */
async function simulateAdoption(snapshot: Exploration, payload: ConditionPayload): Promise<Exploration> {
  await new Promise(resolve => setTimeout(resolve, 360))
  if (payload.base_condition_version !== snapshot.condition_version) throw new ConditionConflictError()
  const conditionVersion = snapshot.condition_version + 1
  return {
    ...snapshot,
    conditions: { ...payload.conditions },
    condition_version: conditionVersion,
    task: snapshot.task ? { ...snapshot.task, condition_version: conditionVersion } : snapshot.task,
  }
}
