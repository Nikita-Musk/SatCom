import { describe, expect, it } from 'vitest'
import { defaultBudgetForm, fromBudgetRequest, missingRequired, solveProblem, toBudgetRequest, type BudgetForm } from './budgetForm'

describe('toBudgetRequest', () => {
  it('maps the default form', () => {
    const r = toBudgetRequest(defaultBudgetForm)
    expect(r.uplink.site.latitude_deg).toBe(5)
    expect(r.uplink.site.longitude_deg).toBe(35)
    expect(r.uplink.site.frequency_ghz).toBe(14.2)
    expect(r.downlink.site.antenna_diameter_m).toBe(2.4)
    expect(r.satellite.longitude_deg).toBe(42)
    expect(r.satellite.transponder.obo_total_db).toBeUndefined()
    expect(r.carrier.information_rate_mbps).toBe(10)
    expect(r.availability).toEqual({ overall_pct: 99.5, uplink_pct: undefined })
    expect(r.rainfall_map).toBe('ITU-R P.837-6')  // the map SatMaster Pro uses
  })

  it('sizes the uplink power by default', () => {
    const r = toBudgetRequest(defaultBudgetForm)
    expect(r.uplink.eirp_dbw).toBeUndefined()
    expect(r.uplink.hpa_power_w).toBeUndefined()
  })

  it('sends an EIRP or an HPA power depending on the mode', () => {
    const eirp = toBudgetRequest({ ...defaultBudgetForm, power_mode: 'eirp', power_value: '66,5' })
    expect(eirp.uplink.eirp_dbw).toBe(66.5)
    expect(eirp.uplink.hpa_power_w).toBeUndefined()
    const hpa = toBudgetRequest({ ...defaultBudgetForm, power_mode: 'hpa_power', power_value: '80' })
    expect(hpa.uplink.hpa_power_w).toBe(80)
    expect(hpa.uplink.eirp_dbw).toBeUndefined()
  })

  it('sends the LNB as a noise figure or as a temperature, never both', () => {
    expect(toBudgetRequest(defaultBudgetForm).downlink.lnb_noise_figure_db).toBeUndefined()
    const nf = toBudgetRequest({ ...defaultBudgetForm, lnb_value: '1,2' }).downlink
    expect(nf.lnb_noise_figure_db).toBe(1.2)
    expect(nf.lnb_temperature_k).toBeUndefined()
    const temp = toBudgetRequest({ ...defaultBudgetForm, lnb_kind: 'temperature', lnb_value: '75' }).downlink
    expect(temp.lnb_temperature_k).toBe(75)
    expect(temp.lnb_noise_figure_db).toBeUndefined()
  })

  it('converts hemisphere letters of both stations and the satellite', () => {
    const form: BudgetForm = {
      ...defaultBudgetForm,
      uplink: { ...defaultBudgetForm.uplink, latitude: '33.9S', longitude: '60W' },
      satellite_longitude: '30W',
    }
    const r = toBudgetRequest(form)
    expect(r.uplink.site.latitude_deg).toBe(-33.9)
    expect(r.uplink.site.longitude_deg).toBe(-60)
    expect(r.satellite.longitude_deg).toBe(-30)
  })

  it('keeps optional values undefined when the field is empty', () => {
    const r = toBudgetRequest(defaultBudgetForm)
    expect(r.uplink.site.antenna_gain_dbi).toBeUndefined()
    expect(r.downlink.mean_radiating_temperature_k).toBeUndefined()
    expect(r.carrier.modem_id).toBeUndefined()
  })

  it('sends a fixed antenna gain, the IBO and the uplink availability when given', () => {
    const form: BudgetForm = {
      ...defaultBudgetForm,
      uplink: { ...defaultBudgetForm.uplink, antenna_gain_dbi: '52,9' },
      ibo_total_db: '',
      uplink_availability_pct: '99.8',
      modem_id: '4',
      mean_radiating_temperature_k: '300',
    }
    const r = toBudgetRequest(form)
    expect(r.uplink.site.antenna_gain_dbi).toBe(52.9)
    expect(r.satellite.transponder.ibo_total_db).toBeUndefined()
    expect(r.availability.uplink_pct).toBe(99.8)
    expect(r.carrier.modem_id).toBe(4)
    expect(r.downlink.mean_radiating_temperature_k).toBe(300)
  })

  it('names the invalid field', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, sfd_reference_dbw_m2: 'abc' })).toThrow(/SFD reference/)
    expect(() => toBudgetRequest({ ...defaultBudgetForm, uplink: { ...defaultBudgetForm.uplink, latitude: '5E' } })).toThrow(/Широта \(Uplink\)/)
    expect(() => toBudgetRequest({ ...defaultBudgetForm, power_mode: 'eirp', power_value: '' })).toThrow(/EIRP несущей/)
    expect(() => toBudgetRequest({ ...defaultBudgetForm, downlink_density: { ...defaultBudgetForm.downlink_density, co_channel_dbhz: 'abc' } })).toThrow(/Csat\/CCIo \(Downlink\)/)
  })

  it('does not share the density objects between uplink and downlink', () => {
    expect(defaultBudgetForm.uplink_density).not.toBe(defaultBudgetForm.downlink_density)
  })

  it('leaves the back-off and C/IM to the program when the fields are empty', () => {
    const r = toBudgetRequest(defaultBudgetForm)
    expect(r.satellite.transponder.ibo_total_db).toBeUndefined()
    expect(r.satellite.transponder.obo_total_db).toBeUndefined()
    expect(r.satellite.transponder.c_over_im_db).toBeUndefined()
    expect(r.uplink.hpa_output_backoff_db).toBeUndefined()
    expect(r.uplink.hpa_type).toBeUndefined()
  })

  it('sends the back-off values that are given', () => {
    const r = toBudgetRequest({
      ...defaultBudgetForm,
      ibo_total_db: '4,48',
      obo_total_db: '3',
      c_over_im_db: '17.44',
      hpa_output_backoff_db: '1.5',
      hpa_type: 'SSPA',
    })
    expect(r.satellite.transponder).toMatchObject({ ibo_total_db: 4.48, obo_total_db: 3, c_over_im_db: 17.44 })
    expect(r.uplink.hpa_output_backoff_db).toBe(1.5)
    expect(r.uplink.hpa_type).toBe('SSPA')
  })

  it('sends the option "C/IM falls with the fade" only when it is on, and takes it back from a request', () => {
    expect(toBudgetRequest(defaultBudgetForm).satellite.transponder.c_over_im_falls_with_fade).toBeUndefined()
    const on = toBudgetRequest({ ...defaultBudgetForm, c_over_im_falls_with_fade: true })
    expect(on.satellite.transponder.c_over_im_falls_with_fade).toBe(true)
    expect(fromBudgetRequest(on).c_over_im_falls_with_fade).toBe(true)
    expect(fromBudgetRequest(toBudgetRequest(defaultBudgetForm)).c_over_im_falls_with_fade).toBe(false)
  })

  it('sends the option "C/IM of a lone carrier as in SatMaster" only when it is on, and takes it back from a request', () => {
    expect(toBudgetRequest(defaultBudgetForm).satellite.transponder.c_over_im_for_lone_carrier).toBeUndefined()
    const on = toBudgetRequest({ ...defaultBudgetForm, c_over_im_for_lone_carrier: true })
    expect(on.satellite.transponder.c_over_im_for_lone_carrier).toBe(true)
    expect(fromBudgetRequest(on).c_over_im_for_lone_carrier).toBe(true)
    expect(fromBudgetRequest(toBudgetRequest(defaultBudgetForm)).c_over_im_for_lone_carrier).toBe(false)
  })

  it('rejects a back-off that is not a number', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, obo_total_db: 'abc' })).toThrow(/OBO total/)
    expect(() => toBudgetRequest({ ...defaultBudgetForm, hpa_output_backoff_db: 'x' })).toThrow(/HPA output back-off/)
  })
})

describe('rate input', () => {
  it('sends the rate in the field the user chose', () => {
    const info = toBudgetRequest(defaultBudgetForm).carrier
    expect(info).toMatchObject({ information_rate_mbps: 10 })
    expect(info.symbol_rate_msps).toBeUndefined()

    const symbol = toBudgetRequest({ ...defaultBudgetForm, rate_kind: 'symbol_rate', rate_value: '6,5' }).carrier
    expect(symbol.symbol_rate_msps).toBe(6.5)
    expect(symbol.information_rate_mbps).toBeUndefined()

    const bandwidth = toBudgetRequest({ ...defaultBudgetForm, rate_kind: 'occupied_bandwidth', rate_value: '8' }).carrier
    expect(bandwidth.occupied_bandwidth_mhz).toBe(8)
    expect(bandwidth.information_rate_mbps).toBeUndefined()
  })

  it('names the rate field when the value is not a number', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, rate_value: 'x' })).toThrow(/Информационная скорость/)
    expect(() => toBudgetRequest({ ...defaultBudgetForm, rate_kind: 'symbol_rate', rate_value: '' })).toThrow(/Символьная скорость/)
  })

  it('may be empty only when the rate itself is being found', () => {
    const form: BudgetForm = { ...defaultBudgetForm, rate_value: '', solve_for: 'information_rate', power_mode: 'eirp', power_value: '60' }
    const r = toBudgetRequest(form).carrier
    expect(r.information_rate_mbps).toBeUndefined()
    expect(r.symbol_rate_msps).toBeUndefined()
  })
})

describe('what to find', () => {
  const withPower: BudgetForm = { ...defaultBudgetForm, power_mode: 'hpa_power', power_value: '40' }

  it('does not ask for anything by default', () => {
    expect(toBudgetRequest(defaultBudgetForm).solve_for).toBeUndefined()
  })

  it('sends the chosen task', () => {
    expect(toBudgetRequest({ ...withPower, solve_for: 'uplink_antenna_diameter' }).solve_for).toBe('uplink_antenna_diameter')
  })

  it('ignores the power input when the power itself is being found', () => {
    const r = toBudgetRequest({ ...withPower, solve_for: 'uplink_power' })
    expect(r.solve_for).toBe('uplink_power')
    expect(r.uplink.hpa_power_w).toBeUndefined()
    expect(r.uplink.eirp_dbw).toBeUndefined()
  })

  it('asks for the HPA power when the uplink dish is being found', () => {
    expect(solveProblem({ ...defaultBudgetForm, solve_for: 'uplink_antenna_diameter' })).toMatch(/мощность HPA/)
    expect(solveProblem({ ...defaultBudgetForm, power_mode: 'eirp', solve_for: 'uplink_antenna_diameter' })).toMatch(/мощность HPA/)
    expect(solveProblem({ ...withPower, solve_for: 'uplink_antenna_diameter' })).toBe('')
  })

  it('asks for a given uplink power for the other tasks', () => {
    for (const task of ['downlink_antenna_diameter', 'information_rate'] as const) {
      expect(solveProblem({ ...defaultBudgetForm, solve_for: task }), task).toMatch(/мощность uplink/)
      expect(solveProblem({ ...defaultBudgetForm, power_mode: 'eirp', solve_for: task }), task).toBe('')
    }
  })

  it('does not ask for anything for the plain calculation and the power search', () => {
    expect(solveProblem(defaultBudgetForm)).toBe('')
    expect(solveProblem({ ...defaultBudgetForm, solve_for: 'uplink_power' })).toBe('')
  })

  it('stops building the request when the task lacks its inputs', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, solve_for: 'information_rate' })).toThrow(/мощность uplink/)
  })
})

describe('availability: a number is a hard requirement, empty is AUTO', () => {
  const withPower: BudgetForm = { ...defaultBudgetForm, power_mode: 'hpa_power', power_value: '40' }

  it('a number goes into the request as it is', () => {
    expect(toBudgetRequest({ ...defaultBudgetForm, overall_availability_pct: '99,99' }).availability.overall_pct).toBe(99.99)
    expect(toBudgetRequest(defaultBudgetForm).availability.overall_pct).toBe(99.5)
  })

  it('is not a required field any more', () => {
    expect(missingRequired({ ...defaultBudgetForm, overall_availability_pct: '' })).toEqual([])
  })

  it('empty availability with a typed number of carriers is a loading plan: no power is needed', () => {
    const empty: BudgetForm = { ...defaultBudgetForm, overall_availability_pct: '' }
    expect(solveProblem(empty)).toMatch(/число несущих/)
    expect(solveProblem({ ...empty, carriers: '4' })).toBe('')
    const request = toBudgetRequest({ ...empty, carriers: '4' })
    expect(request.satellite.transponder.carriers).toBe(4)
    expect(request.availability.overall_pct).toBeUndefined()
    expect(request.uplink.eirp_dbw).toBeUndefined()
    expect(request.uplink.hpa_power_w).toBeUndefined()
  })

  it('empty means AUTO: no value is sent and the server finds the maximal availability', () => {
    const request = toBudgetRequest({ ...withPower, overall_availability_pct: '' })
    expect(request.availability.overall_pct).toBeUndefined()
    expect(request.solve_for).toBeUndefined()
  })

  it('AUTO needs the uplink power', () => {
    expect(solveProblem({ ...defaultBudgetForm, overall_availability_pct: '' })).toMatch(/Доступность AUTO.*мощност/)
    expect(() => toBudgetRequest({ ...defaultBudgetForm, overall_availability_pct: '' })).toThrow(/Доступность AUTO/)
    expect(solveProblem({ ...withPower, overall_availability_pct: '' })).toBe('')
  })

  it('AUTO cannot be combined with another unknown', () => {
    expect(solveProblem({ ...withPower, overall_availability_pct: '', solve_for: 'information_rate' })).toMatch(/именно она и ищется/)
  })

  it('a text is not a number', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, overall_availability_pct: 'много' })).toThrow(/Общая доступность/)
  })

  it('a scenario saved with the availability searched opens as AUTO', () => {
    const request = toBudgetRequest({ ...withPower, overall_availability_pct: '' })
    const asServer = { ...request, solve_for: 'availability' as const, availability: { overall_pct: null as unknown as undefined } }
    const form = fromBudgetRequest(asServer)
    expect(form.overall_availability_pct).toBe('')
    expect(form.solve_for).toBe('none')
    const old = fromBudgetRequest({ ...request, solve_for: 'availability', availability: { overall_pct: 99 } })
    expect(old.overall_availability_pct).toBe('')
  })

  it('a scenario with a number keeps it', () => {
    expect(fromBudgetRequest(toBudgetRequest({ ...defaultBudgetForm, overall_availability_pct: '99.99' })).overall_availability_pct).toBe('99.99')
  })
})
