import { describe, expect, it } from 'vitest'
import { bestIndex, COMPARISON_METRICS } from './compare'
import response from './fixtures/response.json'
import type { LinkBudgetResponse } from './types'

const result = response as LinkBudgetResponse

describe('bestIndex', () => {
  it('finds the highest or lowest value', () => {
    expect(bestIndex([1, 5, 3], 'higher')).toBe(1)
    expect(bestIndex([4, 2, 3], 'lower')).toBe(1)
  })

  it('returns null when nothing should be highlighted', () => {
    expect(bestIndex([1, 5], undefined)).toBeNull()
    expect(bestIndex([2, 2, 2], 'higher')).toBeNull()
    expect(bestIndex([7], 'higher')).toBeNull()
  })

  it('takes the first of equal winners', () => {
    expect(bestIndex([5, 5, 1], 'higher')).toBe(0)
  })
})

describe('COMPARISON_METRICS', () => {
  it('reads real numbers from a calculation result', () => {
    for (const metric of COMPARISON_METRICS) {
      expect(Number.isFinite(metric.value(result))).toBe(true)
    }
  })

  it('has the link margin as a higher-is-better metric', () => {
    const margin = COMPARISON_METRICS.find((m) => m.label === 'Запас по линии')
    expect(margin?.better).toBe('higher')
    expect(margin?.value(result)).toBe(result.performance.link_margin_db)
  })
})
