import { describe, expect, it } from 'vitest'
import { applySatelliteProfile, bandOfFrequency, neighbourFromCandidate, defaultBudgetForm, ebToEs, esToEb, STATION_TYPE_CHOICES, withThresholdMode, profileFromForm, emptyNeighbour, fromBudgetRequest, missingRequired, toBudgetRequest, withBand, type BudgetForm } from './budgetForm'
import type { BudgetRequest } from './budgetTypes'
import { bestIndex, COMPARISON_METRICS } from './compare'
import budgetResponse from './fixtures/budget-response.json'
import type { BudgetResponse } from './budgetTypes'

const filled: BudgetForm = {
  ...defaultBudgetForm,
  uplink: { ...defaultBudgetForm.uplink, latitude: '33.9S', longitude: '60W', altitude_m: '120', coupling_loss_db: '0,4', antenna_efficiency: '0.6', station_type: 'HUB' },
  uplink_density: { none: false, adjacent_channel_dbhz: '142', adjacent_satellite_dbhz: '', co_channel_dbhz: '115' },
  hpa_c_over_imo_dbhz: '140',
  hpa_type: 'TWTA',
  power_mode: 'hpa_power',
  power_value: '80',
  lnb_kind: 'temperature',
  lnb_value: '75',
  satellite_longitude: '30W',
  ibo_total_db: '4,5',
  rate_kind: 'symbol_rate',
  rate_value: '6',
  system_margin_db: '1',
  uplink_availability_pct: '99.7',
  rainfall_map: 'ITU-R P.837-6',
  solve_for: 'downlink_antenna_diameter',
  neighbours: [
    { longitude: '45E', name: 'Соседний', power_offset_db: '-2', bandwidth_mhz: '', center_offset_mhz: '5', orthogonal: false },
    { longitude: '39.5E', name: '', power_offset_db: '', bandwidth_mhz: '27', center_offset_mhz: '', orthogonal: true },
  ],
  antenna_pattern: 'ITU-R S.465-6',
  reuse: true,
  station_xpd_db: '32',
  satellite_xpd_db: '',
}

/** Как приходит с сервера: пропущенные необязательные поля — null. */
function asServerJson(request: BudgetRequest): BudgetRequest {
  const withNulls = (node: unknown): unknown =>
    Array.isArray(node) || node === null || typeof node !== 'object'
      ? node
      : Object.fromEntries(Object.entries(node).map(([k, v]) => [k, withNulls(v)]))
  const data = withNulls(JSON.parse(JSON.stringify(request))) as BudgetRequest
  data.uplink.site.altitude_m ??= null as never
  data.uplink.interference ??= null as never
  data.downlink.lnb_noise_figure_db ??= null as never
  data.carrier.modem_id ??= null as never
  return data
}

describe('fromBudgetRequest', () => {
  it('is the inverse of toBudgetRequest for the defaults (only the required fields)', () => {
    const request = toBudgetRequest(defaultBudgetForm)
    expect(toBudgetRequest(fromBudgetRequest(request))).toEqual(request)
  })

  it('is the inverse for a form with optional fields, hemispheres and a chosen task', () => {
    const request = toBudgetRequest(filled)
    const form = fromBudgetRequest(request)
    expect(toBudgetRequest(form)).toEqual(request)
    expect(form.uplink.latitude).toBe('33.9S')
    expect(form.satellite_longitude).toBe('30W')
    expect(form.lnb_kind).toBe('temperature')
    expect(form.rate_kind).toBe('symbol_rate')
    expect(form.power_mode).toBe('hpa_power')
    expect(form.solve_for).toBe('downlink_antenna_diameter')
  })

  it('treats null from the server as an empty field (AUTO), not as the text "null"', () => {
    const form = fromBudgetRequest(asServerJson(toBudgetRequest(defaultBudgetForm)))
    expect(form.uplink.altitude_m).toBe('')
    expect(form.uplink.coupling_loss_db).toBe('')
    expect(form.uplink_density).toEqual({ none: false, adjacent_channel_dbhz: '', adjacent_satellite_dbhz: '', co_channel_dbhz: '' })
    expect(form.modem_id).toBe('')
    expect(form.power_mode).toBe('sized')
    expect(JSON.stringify(form)).not.toContain('null')
  })

  it('keeps a request without a given rate when the task is to find the rate', () => {
    const request = toBudgetRequest({ ...defaultBudgetForm, rate_value: '', power_mode: 'hpa_power', power_value: '40', solve_for: 'information_rate' })
    const form = fromBudgetRequest(request)
    expect(form.rate_value).toBe('')
    expect(form.solve_for).toBe('information_rate')
  })
})

describe('neighbours and reuse in the form', () => {
  it('are left out of the request when not used (AUTO)', () => {
    const request = toBudgetRequest(defaultBudgetForm)
    expect(request.adjacent_satellites).toBeUndefined()
    expect(request.antenna_pattern).toBeUndefined()
    expect(request.frequency_reuse).toBeUndefined()
  })

  it('are sent with their own fields and read back', () => {
    const request = toBudgetRequest(filled)
    expect(request.adjacent_satellites).toEqual([
      { longitude_deg: 45, name: 'Соседний', power_offset_db: -2, bandwidth_mhz: undefined, center_offset_mhz: 5, orthogonal_polarization: undefined },
      { longitude_deg: 39.5, name: undefined, power_offset_db: undefined, bandwidth_mhz: 27, center_offset_mhz: undefined, orthogonal_polarization: true },
    ])
    expect(request.antenna_pattern).toBe('ITU-R S.465-6')
    expect(request.frequency_reuse).toEqual({ station_xpd_db: 32, satellite_xpd_db: undefined })
    const form = fromBudgetRequest(request)
    expect(form.neighbours.map((n) => n.longitude)).toEqual(['45E', '39.5E'])
    expect(form.neighbours[1].orthogonal).toBe(true)
    expect(form.reuse).toBe(true)
    expect(form.station_xpd_db).toBe('32')
  })

  it('does not send the pattern without neighbours', () => {
    expect(toBudgetRequest({ ...defaultBudgetForm, antenna_pattern: 'ITU-R S.465-6' }).antenna_pattern).toBeUndefined()
  })

  it('reuse without numbers is the AUTO isolation, an empty object', () => {
    expect(toBudgetRequest({ ...defaultBudgetForm, reuse: true }).frequency_reuse).toEqual({ station_xpd_db: undefined, satellite_xpd_db: undefined })
  })

  it('a neighbour without a longitude is a missing required field, with its number', () => {
    const form = { ...defaultBudgetForm, neighbours: [emptyNeighbour(), { ...emptyNeighbour(), longitude: '45E' }, emptyNeighbour()] }
    expect(missingRequired(form)).toEqual(['Долгота соседнего спутника 1', 'Долгота соседнего спутника 3'])
    expect(() => toBudgetRequest(form)).toThrow(/Долгота \(сосед 1\)/)
  })

  it('a neighbour with a letter-less number in the wrong hemisphere range is rejected by name', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, neighbours: [{ ...emptyNeighbour(), longitude: '200E' }] })).toThrow(/сосед 1/)
  })
})

describe('DVB-S2X standard in the form', () => {
  it('is a required choice that starts as DVB-S2', () => {
    expect(defaultBudgetForm.standard).toBe('DVB-S2')
    expect(toBudgetRequest(defaultBudgetForm).carrier.standard).toBe('DVB-S2')
  })

  it('cannot be left empty', () => {
    const form = { ...defaultBudgetForm, standard: '' }
    expect(missingRequired(form)).toEqual(['Стандарт ModCod'])
    expect(() => toBudgetRequest(form)).toThrow(/Стандарт ModCod/)
  })

  it('is sent when chosen and read back from a scenario', () => {
    const request = toBudgetRequest({ ...defaultBudgetForm, standard: 'DVB-S2X', modulation: '64APSK', fec_rate: '7/9' })
    expect(request.carrier).toMatchObject({ standard: 'DVB-S2X', modulation: '64APSK', fec_rate: '7/9' })
    expect(fromBudgetRequest(request).standard).toBe('DVB-S2X')
  })
})

describe('satellite profile and the form', () => {
  const profile = {
    sfd_reference_dbw_m2: -90.5,
    g_over_t_uplink_db_k: 1.2,
    eirp_saturation_dbw: 52,
    bandwidth_mhz: 54,
    transponder_type: 'SSPA' as const,
    g_over_t_reference_db_k: null,
    attenuator_pad_db: null,
    ibo_total_db: 3,
    obo_total_db: null,
    c_over_im_db: 20,
    note: '',
  }

  it('fills the transponder fields that the profile has and leaves the others alone', () => {
    const fields = applySatelliteProfile(profile)
    expect(fields).toEqual({
      sfd_reference_dbw_m2: '-90.5',
      g_over_t_uplink_db_k: '1.2',
      eirp_saturation_dbw: '52',
      bandwidth_mhz: '54',
      transponder_type: 'SSPA',
      ibo_total_db: '3',
      c_over_im_db: '20',
    })
    expect('obo_total_db' in fields).toBe(false)
  })

  it('a satellite without a profile changes nothing', () => {
    expect(applySatelliteProfile(null)).toEqual({})
  })

  it('what the profile fills makes a valid request', () => {
    const form = { ...defaultBudgetForm, ...applySatelliteProfile(profile) }
    const t = toBudgetRequest(form).satellite.transponder
    expect(t).toMatchObject({ sfd_reference_dbw_m2: -90.5, g_over_t_uplink_db_k: 1.2, eirp_saturation_dbw: 52, bandwidth_mhz: 54, type: 'SSPA', ibo_total_db: 3, c_over_im_db: 20 })
  })

  it('collects the profile back from the form, empty fields as null', () => {
    const form = { ...defaultBudgetForm, ...applySatelliteProfile(profile) }
    expect(profileFromForm(form)).toEqual(profile)
    expect(profileFromForm(defaultBudgetForm)).toMatchObject({ obo_total_db: null, transponder_type: null, bandwidth_mhz: 36 })
  })

  it('rejects a text where a number is expected, naming the field', () => {
    expect(() => profileFromForm({ ...defaultBudgetForm, eirp_saturation_dbw: 'abc' })).toThrow(/EIRP насыщения/)
  })
})

describe('carriers in the transponder', () => {
  it('are AUTO (not sent) by default', () => {
    expect(toBudgetRequest(defaultBudgetForm).satellite.transponder.carriers).toBeUndefined()
  })

  it('are sent as a number and read back', () => {
    const request = toBudgetRequest({ ...defaultBudgetForm, carriers: '4' })
    expect(request.satellite.transponder.carriers).toBe(4)
    expect(fromBudgetRequest(request).carriers).toBe('4')
  })

  it('must be a number', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, carriers: 'много' })).toThrow(/Несущих в транспондере/)
  })
})

describe('scenario comparison', () => {
  const response = budgetResponse as BudgetResponse

  it('reads every metric from the budget response as a finite number', () => {
    for (const metric of COMPARISON_METRICS) expect(Number.isFinite(metric.value(response)), metric.label).toBe(true)
  })

  it('the worst margin is the smallest of the three cases', () => {
    const margins = response.cases.map((c) => c.end_to_end.excess_margin_db)
    expect(COMPARISON_METRICS[0].value(response)).toBe(Math.min(...margins))
  })

  it('marks the best value by the direction of the metric', () => {
    expect(bestIndex([1, 3, 2], 'higher')).toBe(1)
    expect(bestIndex([1, 3, 2], 'lower')).toBe(0)
  })

  it('marks nothing when there is nothing to compare', () => {
    expect(bestIndex([5], 'higher')).toBeUndefined()
    expect(bestIndex([2, 2], 'lower')).toBeUndefined()
    expect(bestIndex([1, 3], null)).toBeUndefined()
  })
})

describe('station type and the switch for typical interference', () => {
  it('the station type is VSAT by default and goes into the request', () => {
    expect(defaultBudgetForm.uplink.station_type).toBe('VSAT')
    expect(toBudgetRequest(defaultBudgetForm).uplink.site.station_type).toBe('VSAT')
    const hub = toBudgetRequest({ ...defaultBudgetForm, downlink: { ...defaultBudgetForm.downlink, station_type: 'HUB' } })
    expect(hub.downlink.site.station_type).toBe('HUB')
    expect(hub.uplink.site.station_type).toBe('VSAT')
  })

  it('must be VSAT or HUB, naming the station', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, station_type: '' } })).toThrow(/Тип станции \(Uplink\)/)
  })

  it('is read back from a scenario, a missing one as VSAT', () => {
    const request = toBudgetRequest({ ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, station_type: 'HUB' } })
    expect(fromBudgetRequest(request).uplink.station_type).toBe('HUB')
    const old = toBudgetRequest(defaultBudgetForm)
    delete old.uplink.site.station_type
    expect(fromBudgetRequest(old).uplink.station_type).toBe('VSAT')
  })

  it('"do not account" sends the switch, even with no densities typed', () => {
    const form = { ...defaultBudgetForm, uplink_density: { ...defaultBudgetForm.uplink_density, none: true } }
    expect(toBudgetRequest(form).uplink.interference).toMatchObject({ none: true })
    expect(toBudgetRequest(defaultBudgetForm).uplink.interference).toBeUndefined()
    expect(fromBudgetRequest(toBudgetRequest(form)).uplink_density.none).toBe(true)
  })
})

describe('the choice of the transponder operating point', () => {
  it('follows the link by default and then nothing is sent', () => {
    expect(defaultBudgetForm.balanced).toBe(true)
    expect(toBudgetRequest(defaultBudgetForm).satellite.transponder.balanced).toBeUndefined()
  })

  it('the fixed point of the methodology is sent when the choice is switched off, and read back', () => {
    const request = toBudgetRequest({ ...defaultBudgetForm, balanced: false })
    expect(request.satellite.transponder.balanced).toBe(false)
    expect(fromBudgetRequest(request).balanced).toBe(false)
    expect(fromBudgetRequest(asServerJson(toBudgetRequest(defaultBudgetForm))).balanced).toBe(true)
  })

  it('a scenario saved with the old explicit option still reads as the choice by the link', () => {
    expect(fromBudgetRequest(asServerJson({ ...toBudgetRequest(defaultBudgetForm), satellite: { ...toBudgetRequest(defaultBudgetForm).satellite, transponder: { ...toBudgetRequest(defaultBudgetForm).satellite.transponder, balanced: true } } })).balanced).toBe(true)
  })

  it('the hidden station fields still travel with a saved scenario', () => {
    const form = { ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, coupling_loss_db: '0,8', pointing_error_deg: '0.1', mispoint_loss_db: '0.4' } }
    const request = toBudgetRequest(form)
    expect(request.uplink.site).toMatchObject({ coupling_loss_db: 0.8, pointing_error_deg: 0.1, mispoint_loss_db: 0.4 })
    expect(fromBudgetRequest(request).uplink).toMatchObject({ coupling_loss_db: '0.8', pointing_error_deg: '0.1', mispoint_loss_db: '0.4' })
  })
})

describe('the band of the calculation', () => {
  it('is Ku by default and travels with the request', () => {
    expect(defaultBudgetForm.band).toBe('Ku')
    expect(toBudgetRequest(defaultBudgetForm).band).toBe('Ku')
    expect(toBudgetRequest({ ...defaultBudgetForm, band: 'C' }).band).toBe('C')
  })

  it('is read back from a saved scenario and, for an old one without it, from the uplink frequency', () => {
    const request = toBudgetRequest({ ...defaultBudgetForm, band: 'C' })
    expect(fromBudgetRequest(request).band).toBe('C')
    const old = { ...request, band: undefined }
    expect(fromBudgetRequest(old).band).toBe('Ku') // 14.2 ГГц
    const oldC = { ...old, uplink: { ...old.uplink, site: { ...old.uplink.site, frequency_ghz: 6.2 } } }
    expect(fromBudgetRequest(oldC).band).toBe('C')
  })

  it('knows the band of a frequency', () => {
    expect(bandOfFrequency('6.2')).toBe('C')
    expect(bandOfFrequency('3,8')).toBe('C')
    expect(bandOfFrequency('14.25')).toBe('Ku')
    expect(bandOfFrequency('11.5')).toBe('Ku')
    expect(bandOfFrequency('')).toBe('Ku')
  })

  it('swaps the frequencies that do not fit the new band and keeps those that do', () => {
    const toC = withBand(defaultBudgetForm, 'C')
    expect(toC.band).toBe('C')
    expect(toC.uplink?.frequency_ghz).toBe('6.2')
    expect(toC.downlink?.frequency_ghz).toBe('3.8')
    const typed = { ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, frequency_ghz: '6,425' }, downlink: { ...defaultBudgetForm.downlink, frequency_ghz: '4.0' } }
    const stays = withBand(typed, 'C')
    expect(stays.uplink?.frequency_ghz).toBe('6,425')
    expect(stays.downlink?.frequency_ghz).toBe('4.0')
    const back = withBand({ ...defaultBudgetForm, ...toC } as BudgetForm, 'Ku')
    expect(back.uplink?.frequency_ghz).toBe('14.2')
    expect(back.downlink?.frequency_ghz).toBe('11.5')
  })

  it('does not touch the other fields of the stations', () => {
    const form = { ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, antenna_diameter_m: '4.5', station_type: 'HUB' as const } }
    const changed = withBand(form, 'C')
    expect(changed.uplink?.antenna_diameter_m).toBe('4.5')
    expect(changed.uplink?.station_type).toBe('HUB')
  })
})

describe('the demodulator threshold: from the ModCod or typed', () => {
  const qpsk34 = { ideal_es_n0_db: 4.03, spectral_efficiency: 1.487473 }

  it('follows the ModCod by default and sends nothing', () => {
    expect(defaultBudgetForm.threshold_mode).toBe('modcod')
    const carrier = toBudgetRequest(defaultBudgetForm).carrier
    expect(carrier.required_es_n0_db).toBeUndefined()
    expect(carrier.required_eb_n0_db).toBeUndefined()
  })

  it('converts between Es/N0 and Eb/N0 with the spectral efficiency (ETSI EN 302 307-1, Table 13)', () => {
    expect(esToEb(4.03, 1.487473)).toBeCloseTo(2.3, 1) // QPSK 3/4: 2.31 дБ
    expect(ebToEs(esToEb(7.91, 2.228124), 2.228124)).toBeCloseTo(7.91, 10)
  })

  it('sends the typed Es/N0 or Eb/N0 and reads it back from a saved scenario', () => {
    const es = toBudgetRequest({ ...defaultBudgetForm, threshold_mode: 'es_n0', threshold_value: '5,2' }).carrier
    expect(es.required_es_n0_db).toBe(5.2)
    expect(es.required_eb_n0_db).toBeUndefined()
    const eb = toBudgetRequest({ ...defaultBudgetForm, threshold_mode: 'eb_n0', threshold_value: '3.1' }).carrier
    expect(eb.required_eb_n0_db).toBe(3.1)
    expect(eb.required_es_n0_db).toBeUndefined()
    const back = fromBudgetRequest(toBudgetRequest({ ...defaultBudgetForm, threshold_mode: 'eb_n0', threshold_value: '3.1' }))
    expect([back.threshold_mode, back.threshold_value]).toEqual(['eb_n0', '3.1'])
    const backEs = fromBudgetRequest(toBudgetRequest({ ...defaultBudgetForm, threshold_mode: 'es_n0', threshold_value: '5.2' }))
    expect([backEs.threshold_mode, backEs.threshold_value]).toEqual(['es_n0', '5.2'])
    expect(fromBudgetRequest(toBudgetRequest(defaultBudgetForm)).threshold_mode).toBe('modcod')
  })

  it('does not build a request while a manual threshold is empty', () => {
    const form = { ...defaultBudgetForm, threshold_mode: 'es_n0' as const, threshold_value: '' }
    expect(() => toBudgetRequest(form)).toThrow(/Es\/N0/)
    expect(missingRequired(form)).toContain('Требуемый Es/N0')
    expect(missingRequired({ ...form, threshold_mode: 'eb_n0' })).toContain('Требуемый Eb/N0')
    expect(missingRequired({ ...form, threshold_value: '5' })).not.toContain('Требуемый Es/N0')
  })

  it('fills the field from the ModCod when the manual entry is switched on, and converts what was typed', () => {
    const toEs = withThresholdMode(defaultBudgetForm, 'es_n0', qpsk34)
    expect([toEs.threshold_mode, toEs.threshold_value]).toEqual(['es_n0', '4.03'])
    const toEb = withThresholdMode(defaultBudgetForm, 'eb_n0', qpsk34)
    expect(toEb.threshold_mode).toBe('eb_n0')
    expect(Number(toEb.threshold_value)).toBeCloseTo(2.31, 2)
    // введено Es/N0 = 5 → при переключении на Eb/N0 число пересчитывается
    const typed = { ...defaultBudgetForm, threshold_mode: 'es_n0' as const, threshold_value: '5' }
    expect(Number(withThresholdMode(typed, 'eb_n0', qpsk34).threshold_value)).toBeCloseTo(5 - 10 * Math.log10(1.487473), 2)
    expect(withThresholdMode(typed, 'modcod', qpsk34)).toEqual({ threshold_mode: 'modcod', threshold_value: '' })
  })

  it('keeps the typed value when there is no ModCod to convert with', () => {
    const typed = { ...defaultBudgetForm, threshold_mode: 'es_n0' as const, threshold_value: '5' }
    expect(withThresholdMode(typed, 'eb_n0', undefined)).toEqual({ threshold_mode: 'eb_n0', threshold_value: '5' })
  })
})

describe('the station type with the standard coupling loss', () => {
  it('offers VSAT, HUB and a standard station of 0.5 dB', () => {
    expect(STATION_TYPE_CHOICES.map(([value]) => value)).toEqual(['VSAT', 'HUB', 'DEFAULT'])
    expect(STATION_TYPE_CHOICES.find(([value]) => value === 'DEFAULT')?.[1]).toContain('0.5')
  })

  it('is sent as it is and read back', () => {
    const form = { ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, station_type: 'DEFAULT' } }
    const request = toBudgetRequest(form)
    expect(request.uplink.site.station_type).toBe('DEFAULT')
    expect(fromBudgetRequest(request).uplink.station_type).toBe('DEFAULT')
  })

  it('still rejects an unknown type', () => {
    const form = { ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, station_type: 'GATEWAY' } }
    expect(() => toBudgetRequest(form)).toThrow(/Тип станции/)
  })
})

describe('a neighbour from the catalogue', () => {
  it('takes the slot and the name, the rest stays AUTO', () => {
    const n = neighbourFromCandidate({ id: 7, name: 'YAHSAT 1A', norad_id: 37392, longitude_deg: 52.51, separation_deg: 1.0, east: true })
    expect(n.name).toBe('YAHSAT 1A')
    expect(n.longitude).toMatch(/52[.,]51.*E|52[.,]51°/i)
    expect([n.power_offset_db, n.bandwidth_mhz, n.center_offset_mhz, n.orthogonal]).toEqual(['', '', '', false])
  })

  it('goes into the request as a neighbour with the longitude of the catalogue', () => {
    const n = neighbourFromCandidate({ id: 8, name: 'WEST 2', norad_id: 1, longitude_deg: 49.5, separation_deg: 2, east: false })
    const request = toBudgetRequest({ ...defaultBudgetForm, neighbours: [n] })
    expect(request.adjacent_satellites?.[0].longitude_deg).toBeCloseTo(49.5, 6)
    expect(request.adjacent_satellites?.[0].name).toBe('WEST 2')
  })
})

describe('named polarization', () => {
  it('is sent by name so that the server can add the skew, and read back', () => {
    const form: BudgetForm = { ...filled, uplink: { ...filled.uplink, polarization: 'vertical' }, downlink: { ...filled.downlink, polarization: 'horizontal' } }
    const request = toBudgetRequest(form)
    expect(request.uplink.site.polarization).toBe('vertical')
    expect(request.downlink.site.polarization).toBe('horizontal')
    expect(request.uplink.site.polarization_tilt_deg).toBeUndefined()
    const back = fromBudgetRequest(asServerJson(request))
    expect(back.uplink.polarization).toBe('vertical')
    expect(back.downlink.polarization).toBe('horizontal')
  })

  it('stays AUTO when nothing is chosen, and a saved tilt is kept as it was', () => {
    expect(toBudgetRequest(filled).uplink.site.polarization).toBeUndefined()
    const request = toBudgetRequest({ ...filled, uplink: { ...filled.uplink, polarization_tilt_deg: '30' } })
    expect(request.uplink.site.polarization_tilt_deg).toBe(30)
    expect(fromBudgetRequest(asServerJson(request)).uplink.polarization_tilt_deg).toBe('30')
  })
})
