import { describe, expect, it } from 'vitest'
import { suggestRange } from './ranges'

describe('suggestRange', () => {
  it('spans half to one and a half times the current value', () => {
    expect(suggestRange('downlink_antenna_diameter_m', 1.8)).toEqual([0.9, 2.7])
    expect(suggestRange('hpa_power_w', 100)).toEqual([50, 150])
  })

  it('keeps availability inside the model range', () => {
    expect(suggestRange('overall_availability_pct', 99.9)).toEqual([95, 99.99])
  })

  it('falls back to a default when the value is AUTO', () => {
    expect(suggestRange('lnb_noise_figure_db', null)).toEqual([1, 10])
  })

  it('goes around zero and negative values (dB quantities such as SFD)', () => {
    expect(suggestRange('sfd_reference_dbw_m2', -85)).toEqual([-90, -80])
    expect(suggestRange('system_margin_db', 0)).toEqual([-5, 5])
  })

  it('rounds to three significant digits', () => {
    expect(suggestRange('hpa_power_w', 33.333333)).toEqual([16.7, 50])
  })
})
