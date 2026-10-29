import { describe, expect, it } from 'vitest'
import { defaultBudgetForm } from './budgetForm'
import { defaultNetworkForm } from './networkForm'
import { mergeDefaults } from './persist'

describe('a stored form over the defaults', () => {
  it('takes the stored values of the known fields', () => {
    const stored = { ...defaultBudgetForm, bandwidth_mhz: '54', uplink: { ...defaultBudgetForm.uplink, antenna_diameter_m: '9.1' } }
    const merged = mergeDefaults(defaultBudgetForm, JSON.parse(JSON.stringify(stored)))
    expect(merged.bandwidth_mhz).toBe('54')
    expect(merged.uplink.antenna_diameter_m).toBe('9.1')
    expect(merged.downlink).toEqual(defaultBudgetForm.downlink)
  })

  it('fills fields an older version did not have and drops the ones it no longer knows', () => {
    const { balanced: _dropped, ...older } = defaultBudgetForm
    const merged = mergeDefaults(defaultBudgetForm, { ...older, removed_long_ago: 'x', uplink: { latitude: '10N' } })
    expect(merged.balanced).toBe(defaultBudgetForm.balanced)
    expect('removed_long_ago' in merged).toBe(false)
    expect(merged.uplink.latitude).toBe('10N')
    expect(merged.uplink.frequency_ghz).toBe(defaultBudgetForm.uplink.frequency_ghz)
  })

  it('ignores a value of another type and anything that is not a form', () => {
    expect(mergeDefaults(defaultBudgetForm, { ...defaultBudgetForm, balanced: 'yes' }).balanced).toBe(defaultBudgetForm.balanced)
    expect(mergeDefaults(defaultBudgetForm, null)).toEqual(defaultBudgetForm)
    expect(mergeDefaults(defaultBudgetForm, [1, 2])).toEqual(defaultBudgetForm)
  })

  it('keeps the stored neighbours and the two stations of a network', () => {
    const neighbour = { longitude: '45E', name: 'N', power_offset_db: '', bandwidth_mhz: '', center_offset_mhz: '', orthogonal: true }
    expect(mergeDefaults(defaultBudgetForm, { ...defaultBudgetForm, neighbours: [neighbour] }).neighbours).toEqual([neighbour])
    const stations = defaultNetworkForm.stations.map((s, i) => ({ ...s, name: `S${i}` }))
    expect(mergeDefaults(defaultNetworkForm, { ...defaultNetworkForm, stations }).stations.map((s) => s.name)).toEqual(['S0', 'S1'])
    // три станции вместо двух — форма не той версии: остаются значения по умолчанию
    expect(mergeDefaults(defaultNetworkForm, { ...defaultNetworkForm, stations: [...stations, stations[0]] }).stations).toEqual(defaultNetworkForm.stations)
  })
})
