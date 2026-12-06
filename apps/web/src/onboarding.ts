export type TourStepId = 'map' | 'detail' | 'research' | 'own-question' | 'top'

export interface TourRect {
  x: number
  y: number
  w: number
  h: number
}

export interface TourStep {
  id: TourStepId
  anchor: string | null
  title: string
  body: string
  primary?: string
  secondary?: string
}

export const TOUR_STEPS: readonly TourStep[] = [
  {
    id: 'top',
    anchor: '[data-tour="top"]',
    title: '从一个问题开始',
    body: '在搜索框写下问题，按回车开始。上方可以查看和修改学习条件，点「怎么用」可以重看导览。',
  },
  {
    id: 'map',
    anchor: '[data-tour="map"]',
    title: '三层地图',
    body: '地图按问题、材料和 AI 的推测排列。连线告诉你它们怎样互相支持或反驳。点卡片可查看详情，双击可展开细读。',
  },
  {
    id: 'detail',
    anchor: '[data-tour="detail"]',
    title: '查看观点依据',
    body: '看这条观点是根据材料概括的，还是 AI 做出的推测。下面可以查看材料摘录，并沿着链接打开来源页。',
  },
  {
    id: 'research',
    anchor: '[data-tour="research"]',
    title: '改条件，找更多材料',
    body: '可以更改学习目标和使用方式，看看哪些观点还适用。也可以继续查找，有新发现就会补到地图上。',
  },
  {
    id: 'own-question',
    anchor: null,
    title: '你试试',
    body: '试着输入一个你关心的问题，看看 Prism 能找到哪些材料。',
    primary: '用我的问题开始',
    secondary: '先逛逛',
  },
]

export interface StorageLike {
  getItem(key: string): string | null
  setItem(key: string, value: string): void
}

export const TOUR_KEYS = {
  done: 'prism.onboarded:v1',
  step: 'prism.tour.step:v1',
  bubble: 'prism.tour.bubble:v1',
} as const

export type TourOutcome = 'done' | 'skipped'

export interface TourStore {
  isDone(): boolean
  outcome(): TourOutcome | null
  markDone(outcome: TourOutcome): void
  readStep(): number
  writeStep(index: number): void
  shouldShowBubble(): boolean
  markBubbleSeen(): void
  reset(): void
}

export function clampStep(index: number): number {
  if (!Number.isFinite(index)) return 0
  return Math.min(TOUR_STEPS.length - 1, Math.max(0, Math.trunc(index)))
}

export function resolveTourStorage(
  read: () => StorageLike | null = () => window.localStorage,
): StorageLike | null {
  try {
    return read()
  } catch {
    // 浏览器或 iframe 可能禁用 storage，访问属性本身就会抛 SecurityError。
    return null
  }
}

export function createTourStore(storage: StorageLike | null): TourStore {
  const read = (key: string): string | null => {
    try {
      return storage?.getItem(key) ?? null
    } catch {
      return null
    }
  }
  const write = (key: string, value: string): void => {
    try {
      storage?.setItem(key, value)
    } catch {
      // 隐私模式或配额满时静默失败，导览仍可用，只是下次还会出现
    }
  }

  return {
    isDone: () => {
      const value = read(TOUR_KEYS.done)
      return value === 'done' || value === 'skipped'
    },
    outcome: () => {
      const value = read(TOUR_KEYS.done)
      return value === 'done' || value === 'skipped' ? value : null
    },
    markDone: (outcome) => write(TOUR_KEYS.done, outcome),
    readStep: () => clampStep(Number(read(TOUR_KEYS.step) ?? 0)),
    writeStep: (index) => write(TOUR_KEYS.step, String(clampStep(index))),
    shouldShowBubble: () => {
      const done = read(TOUR_KEYS.done)
      return (done !== 'done' && done !== 'skipped') && !read(TOUR_KEYS.bubble)
    },
    markBubbleSeen: () => write(TOUR_KEYS.bubble, '1'),
    reset: () => {
      write(TOUR_KEYS.done, '')
      write(TOUR_KEYS.bubble, '')
      write(TOUR_KEYS.step, '0')
    },
  }
}

export function shouldOpenFromUrl(search: string): boolean {
  try {
    const params = new URLSearchParams(search)
    return params.get('tour') === '1'
  } catch {
    return false
  }
}

export function shouldResetFromUrl(search: string): boolean {
  try {
    return new URLSearchParams(search).get('first') === '1'
  } catch {
    return false
  }
}
