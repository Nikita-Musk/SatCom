import { describe, expect, it } from 'vitest'
import { defaultBudgetForm, fromBudgetRequest, toBudgetRequest, type BudgetForm } from './budgetForm'
import type { BudgetRequest } from './budgetTypes'
import { bestIndex, COMPARISON_METRICS } from './compare'
import budgetResponse from './fixtures/budget-response.json'
import type { BudgetResponse } from './budgetTypes'

const filled: BudgetForm = {
  ...defaultBudgetForm,
  uplink: { ...defaultBudgetForm.uplink, latitude: '33.9S', longitude: '60W', altitude_m: '120', coupling_loss_db: '0,4', antenna_efficiency: '0.6' },
  uplink_density: { adjacent_channel_dbhz: '142', adjacent_satellite_dbhz: '', co_channel_dbhz: '115' },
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
    expect(form.uplink_density).toEqual({ adjacent_channel_dbhz: '', adjacent_satellite_dbhz: '', co_channel_dbhz: '' })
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
