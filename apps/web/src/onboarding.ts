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
    title: '最上面这一排',
    body: '在搜索框里写下问题，按回车开始；右侧顶栏显示当前条件，「怎么用」随时可以重看这五步。',
  },
  {
    id: 'map',
    anchor: '[data-tour="map"]',
    title: '三层地图',
    body: '问题在左，材料在中，推断在右。连线表示它们怎么互相回应、支持或反驳。点卡片选中，双击展开细读。',
  },
  {
    id: 'detail',
    anchor: '[data-tour="detail"]',
    title: '依据与原文',
    body: '右边先告诉你这张卡是什么：作者原话、来源概括，还是 AI 推断。再往下是摘录、作者和原文链接——能核对，才敢信。',
  },
  {
    id: 'research',
    anchor: '[data-tour="research"]',
    title: '条件与补查',
    body: '改条件，会按新条件重新审视结论；补查，会往图上加新卡并标出来。两者都不会挪动你已经看到的卡片位置。',
  },
  {
    id: 'own-question',
    anchor: null,
    title: '你试试',
    body: '现在轮到你：输入一个你真正关心的问题，系统会检索知乎材料并生成一张自己的地图。不急，先看样例也可以。',
    primary: '用我的问题开始',
    secondary: '先看样例',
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
