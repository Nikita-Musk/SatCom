import { describe, expect, it } from 'vitest'
import { suggestRange } from './ranges'

describe('suggestRange', () => {
  it('spans half to one and a half times the current value', () => {
    expect(suggestRange('rx_antenna_diameter_m', 1.8)).toEqual([0.9, 2.7])
    expect(suggestRange('tx_power_w', 100)).toEqual([50, 150])
  })

  it('keeps availability inside the model range', () => {
    expect(suggestRange('availability_pct', 99.9)).toEqual([95, 99.99])
  })

  it('falls back to a default for unknown or non-positive values', () => {
    expect(suggestRange('satellite_eirp_dbw', null)).toEqual([1, 10])
    expect(suggestRange('satellite_eirp_dbw', -3)).toEqual([1, 10])
  })

  it('rounds to three significant digits', () => {
    expect(suggestRange('tx_power_w', 33.333333)).toEqual([16.7, 50])
  })
})
