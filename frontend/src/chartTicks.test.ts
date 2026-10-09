import { describe, expect, it } from 'vitest'
import { niceTicks } from './chartTicks'

describe('niceTicks', () => {
  it('uses round steps inside the range', () => {
    expect(niceTicks(0, 10)).toEqual([0, 2, 4, 6, 8, 10])
    expect(niceTicks(0.9, 2.7)).toEqual([1, 1.2, 1.4, 1.6, 1.8, 2, 2.2, 2.4, 2.6])
  })

  it('handles negative ranges and fractions without float noise', () => {
    expect(niceTicks(-5, 5)).toEqual([-4, -2, 0, 2, 4])
    expect(niceTicks(0, 0.3)).toEqual([0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3])
  })

  it('works for a single value and rejects non-finite input', () => {
    expect(niceTicks(3, 3)).toEqual([3])
    expect(niceTicks(NaN, 3)).toEqual([])
  })

  it('stays within the requested bounds', () => {
    const ticks = niceTicks(95, 99.99)
    expect(Math.min(...ticks)).toBeGreaterThanOrEqual(95)
    expect(Math.max(...ticks)).toBeLessThanOrEqual(99.99)
  })
})
