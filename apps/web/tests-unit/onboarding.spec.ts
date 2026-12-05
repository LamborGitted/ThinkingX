import { describe, expect, it } from 'vitest'
import {
  clampStep,
  createTourStore,
  resolveTourStorage,
  TOUR_KEYS,
  shouldOpenFromUrl,
  shouldResetFromUrl,
  TOUR_STEPS,
  type StorageLike,
} from '../src/onboarding'

function memoryStorage(): StorageLike & { data: Map<string, string> } {
  const data = new Map<string, string>()
  return {
    data,
    getItem: key => data.get(key) ?? null,
    setItem: (key, value) => {
      data.set(key, value)
    },
  }
}

describe('tour steps', () => {
  it('keeps five steps in reading order', () => {
    expect(TOUR_STEPS.map(step => step.id)).toEqual(['top', 'map', 'detail', 'research', 'own-question'])
    expect(TOUR_STEPS.map(step => step.anchor)).toEqual([
      '[data-tour="top"]',
      '[data-tour="map"]',
      '[data-tour="detail"]',
      '[data-tour="research"]',
      null,
    ])
  })

  it('gives the last step two ways out', () => {
    const last = TOUR_STEPS[TOUR_STEPS.length - 1]
    expect(last.primary).toBeTruthy()
    expect(last.secondary).toBeTruthy()
  })

  it('clamps indexes to a real step', () => {
    expect(clampStep(-3)).toBe(0)
    expect(clampStep(1.8)).toBe(1)
    expect(clampStep(99)).toBe(TOUR_STEPS.length - 1)
    expect(clampStep(Number.NaN)).toBe(0)
  })
})

describe('tour store', () => {
  it('starts fresh: bubble once, no step recorded', () => {
    const store = createTourStore(memoryStorage())
    expect(store.isDone()).toBe(false)
    expect(store.outcome()).toBeNull()
    expect(store.shouldShowBubble()).toBe(true)
    expect(store.readStep()).toBe(0)
  })

  it('remembers completion and how it ended', () => {
    const store = createTourStore(memoryStorage())
    store.markDone('skipped')
    expect(store.isDone()).toBe(true)
    expect(store.outcome()).toBe('skipped')
    store.markDone('done')
    expect(store.outcome()).toBe('done')
  })

  it('marks the bubble seen without skipping the tour', () => {
    const store = createTourStore(memoryStorage())
    store.markBubbleSeen()
    expect(store.shouldShowBubble()).toBe(false)
    expect(store.isDone()).toBe(false)
  })

  it('persists and clamps the current step', () => {
    const storage = memoryStorage()
    const store = createTourStore(storage)
    store.writeStep(2)
    expect(storage.data.get(TOUR_KEYS.step)).toBe('2')
    expect(createTourStore(storage).readStep()).toBe(2)
    store.writeStep(9)
    expect(store.readStep()).toBe(TOUR_STEPS.length - 1)
  })

  it('survives storage that throws (private mode)', () => {
    const broken: StorageLike = {
      getItem: () => {
        throw new Error('blocked')
      },
      setItem: () => {
        throw new Error('blocked')
      },
    }
    const store = createTourStore(broken)
    expect(() => store.markDone('done')).not.toThrow()
    expect(store.isDone()).toBe(false)
    expect(store.shouldShowBubble()).toBe(true)
  })

  it('falls back when reading localStorage itself throws', () => {
    const storage = resolveTourStorage(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    expect(storage).toBeNull()
    const store = createTourStore(storage)
    expect(store.isDone()).toBe(false)
    expect(() => store.markDone('done')).not.toThrow()
  })

  it('resets back to first visit', () => {
    const store = createTourStore(memoryStorage())
    store.markBubbleSeen()
    store.markDone('done')
    store.writeStep(2)
    store.reset()
    expect(store.isDone()).toBe(false)
    expect(store.readStep()).toBe(0)
    expect(store.shouldShowBubble()).toBe(true)
  })
})

describe('tour url flag', () => {
  it('opens only for tour=1', () => {
    expect(shouldOpenFromUrl('?tour=1')).toBe(true)
    expect(shouldOpenFromUrl('?exploration=x&tour=1')).toBe(true)
    expect(shouldOpenFromUrl('?tour=0')).toBe(false)
    expect(shouldOpenFromUrl('')).toBe(false)
  })

  it('resets onboarding only for first=1', () => {
    expect(shouldResetFromUrl('?first=1')).toBe(true)
    expect(shouldResetFromUrl('?exploration=x&first=1')).toBe(true)
    expect(shouldResetFromUrl('?first=0')).toBe(false)
    expect(shouldResetFromUrl('')).toBe(false)
  })
})
