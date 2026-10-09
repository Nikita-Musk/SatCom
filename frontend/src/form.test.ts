import { describe, expect, it } from 'vitest'
import { defaultForm, toRequest } from './form'

describe('toRequest', () => {
  it('maps the default form to an API request', () => {
    const r = toRequest(defaultForm)
    expect(r.propagation.ground_station.latitude_deg).toBe(55.75)
    expect(r.propagation.ground_station.longitude_deg).toBe(37.62)
    expect(r.propagation.satellite_position.longitude_deg).toBe(51.5)
    expect(r.satellite).toEqual({ eirp_dbw: 50, g_over_t_db_k: 3 })
    expect(r.link_params.bandwidth_hz).toBe(36e6)
    expect(r.link_params.uplink_frequency_ghz).toBe(14)
    expect(r.propagation.elevation_deg).toBeUndefined()
    expect(r.propagation.climate_zone).toBeUndefined()
    expect(r.propagation.rain_rate_001_mm_h).toBeUndefined()
    expect(r.propagation.polarization_tilt_deg).toBe(45)
  })

  it('converts hemisphere letters to signed degrees', () => {
    const r = toRequest({ ...defaultForm, gs_latitude: '32S', gs_longitude: '60W', sat_longitude: '30W' })
    expect(r.propagation.ground_station.latitude_deg).toBe(-32)
    expect(r.propagation.ground_station.longitude_deg).toBe(-60)
    expect(r.propagation.satellite_position.longitude_deg).toBe(-30)
  })

  it('reports which field is invalid', () => {
    expect(() => toRequest({ ...defaultForm, gs_latitude: '60W' })).toThrow(/Широта станции/)
    expect(() => toRequest({ ...defaultForm, sat_eirp_dbw: 'abc' })).toThrow(/EIRP спутника/)
  })
})
