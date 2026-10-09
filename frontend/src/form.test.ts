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
        { name: 'Интермод', c_over_i_db: '28,5', bandwidth_mhz: '', center_offset_mhz: '' },
        { name: ' ', c_over_i_db: '22', bandwidth_mhz: '72', center_offset_mhz: '-18' },
      ],
    })
    expect(r.interference).toEqual([
      { name: 'Интермод', c_over_i_db: 28.5, bandwidth_mhz: undefined, center_offset_mhz: 0 },
      { name: 'Помеха 2', c_over_i_db: 22, bandwidth_mhz: 72, center_offset_mhz: -18 },
    ])
  })

  it('reports invalid interference values', () => {
    expect(() => toRequest({ ...defaultForm, interference: [{ name: 'x', c_over_i_db: '', bandwidth_mhz: '', center_offset_mhz: '' }] })).toThrow(/C\/I помехи 1/)
  })

  it('maps adjacent satellites with hemisphere letters', () => {
    const r = toRequest({
      ...defaultForm,
      adjacent_satellites: [
        { name: '', longitude: '53.5E', eirp_dbw: '50', bandwidth_mhz: '', center_offset_mhz: '', orthogonal_polarization: true },
        { name: 'West', longitude: '30W', eirp_dbw: '48,5', bandwidth_mhz: '72', center_offset_mhz: '5', orthogonal_polarization: false },
      ],
    })
    expect(r.adjacent_satellites[0]).toEqual({
      name: undefined,
      longitude_deg: 53.5,
      eirp_dbw: 50,
      bandwidth_mhz: undefined,
      center_offset_mhz: 0,
      orthogonal_polarization: true,
    })
    expect(r.adjacent_satellites[1].longitude_deg).toBe(-30)
    expect(r.adjacent_satellites[1].eirp_dbw).toBe(48.5)
  })

  it('rejects an adjacent satellite longitude with a latitude letter', () => {
    const bad = { name: '', longitude: '53N', eirp_dbw: '50', bandwidth_mhz: '', center_offset_mhz: '', orthogonal_polarization: false }
    expect(() => toRequest({ ...defaultForm, adjacent_satellites: [bad] })).toThrow(/Долгота соседнего спутника 1/)
  })

  it('sends frequency reuse and the antenna pattern', () => {
    expect(toRequest(defaultForm).frequency_reuse).toBeUndefined()
    expect(toRequest(defaultForm).antenna_pattern).toBe('ITU-R S.580-6')
    const r = toRequest({ ...defaultForm, reuse_enabled: true, station_xpd_db: '28', antenna_pattern: 'ITU-R S.465-6' })
    expect(r.frequency_reuse).toEqual({ station_xpd_db: 28, satellite_xpd_db: 30 })
    expect(r.antenna_pattern).toBe('ITU-R S.465-6')
  })
})
