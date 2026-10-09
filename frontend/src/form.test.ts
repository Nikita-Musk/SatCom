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
    expect(r.transmit_side.pointing_error_deg).toBe(0)
    expect(r.transmit_side.amplifier).toBeUndefined()
    expect(r.interference).toEqual([])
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

  it('sends amplifier settings only when enabled', () => {
    const on = toRequest({ ...defaultForm, amplifier_enabled: true, amplifier_type: 'SSPA', amplifier_ibo_db: '3' })
    expect(on.transmit_side.amplifier).toEqual({ type: 'SSPA', ibo_db: 3 })
    const auto = toRequest({ ...defaultForm, amplifier_enabled: true })
    expect(auto.transmit_side.amplifier?.ibo_db).toBeUndefined()
  })

  it('maps interference rows and names unnamed ones', () => {
    const r = toRequest({
      ...defaultForm,
      interference: [
        { name: 'ASI', c_over_i_db: '28,5' },
        { name: ' ', c_over_i_db: '22' },
      ],
    })
    expect(r.interference).toEqual([
      { name: 'ASI', c_over_i_db: 28.5 },
      { name: 'Помеха 2', c_over_i_db: 22 },
    ])
  })

  it('reports invalid interference values', () => {
    expect(() => toRequest({ ...defaultForm, interference: [{ name: 'x', c_over_i_db: '' }] })).toThrow(/C\/I помехи 1/)
  })
})
