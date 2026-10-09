import { describe, expect, it } from 'vitest'
import { defaultBudgetForm, toBudgetRequest, type BudgetForm } from './budgetForm'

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
    expect(r.rainfall_map).toBe('ITU-R P.837-7')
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
    const nf = toBudgetRequest(defaultBudgetForm).downlink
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
    expect(() => toBudgetRequest({ ...defaultBudgetForm, downlink_density: { ...defaultBudgetForm.downlink_density, co_channel_dbhz: '' } })).toThrow(/Csat\/CCIo \(Downlink\)/)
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
    expect(r.uplink.hpa_type).toBe('TWTA')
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

  it('rejects a back-off that is not a number', () => {
    expect(() => toBudgetRequest({ ...defaultBudgetForm, obo_total_db: 'abc' })).toThrow(/OBO total/)
    expect(() => toBudgetRequest({ ...defaultBudgetForm, hpa_output_backoff_db: 'x' })).toThrow(/HPA output back-off/)
  })
})
