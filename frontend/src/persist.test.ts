import { describe, expect, it } from 'vitest'
import { createElement } from 'react'
import { renderToString } from 'react-dom/server'
import { defaultBudgetForm, emptyNeighbour, upgradeStoredBudgetForm } from './budgetForm'
import { ErrorBoundary } from './ErrorBoundary'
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

  it('keeps the stored neighbours and the stations of a network, any number of them', () => {
    const neighbour = { longitude: '45E', name: 'N', power_offset_db: '', bandwidth_mhz: '', center_offset_mhz: '', orthogonal: true }
    expect(mergeDefaults(defaultBudgetForm, { ...defaultBudgetForm, neighbours: [neighbour] }).neighbours).toEqual([neighbour])
    const stations = defaultNetworkForm.stations.map((s, i) => ({ ...s, name: `S${i}` }))
    expect(mergeDefaults(defaultNetworkForm, { ...defaultNetworkForm, stations }).stations.map((s) => s.name)).toEqual(['S0', 'S1'])
    // звезда: три и более станций — сохранённые remotes подставляются по образцу первой
    const three = mergeDefaults(defaultNetworkForm, { ...defaultNetworkForm, stations: [...stations, stations[0]] }).stations
    expect(three.map((s) => s.name)).toEqual(['S0', 'S1', 'S0'])
    expect(three[2].tx_frequency_ghz).toBe(stations[0].tx_frequency_ghz)
  })
})

describe('a stored budget form of an older version', () => {
  it('fills the fields a stored neighbour lacks, so the form cannot break on them', () => {
    const stored = { ...defaultBudgetForm, pilots: false, neighbours: [{ longitude: '45E' }, 'junk'] }
    const merged = mergeDefaults(defaultBudgetForm, upgradeStoredBudgetForm(JSON.parse(JSON.stringify(stored))))
    expect(merged.neighbours).toEqual([{ ...emptyNeighbour(), longitude: '45E' }, emptyNeighbour()])
  })

  it('a form saved before the C/IM of a lone carrier became the SatMaster default gets the new default', () => {
    const { pilots: _absent, ...older } = { ...defaultBudgetForm, c_over_im_for_lone_carrier: false }
    expect(mergeDefaults(defaultBudgetForm, upgradeStoredBudgetForm(older)).c_over_im_for_lone_carrier).toBe(true)
    // в новой форме это уже выбор пользователя
    const newer = { ...defaultBudgetForm, c_over_im_for_lone_carrier: false }
    expect(mergeDefaults(defaultBudgetForm, upgradeStoredBudgetForm(newer)).c_over_im_for_lone_carrier).toBe(false)
  })
})

describe('the error screen', () => {
  it('catches a render error instead of leaving an empty page', () => {
    expect(ErrorBoundary.getDerivedStateFromError(new Error('boom'))).toEqual({ error: new Error('boom') })
    const screen = renderToString(
      createElement(class extends ErrorBoundary {
        state = { error: new Error('boom') }
      }, null, null),
    )
    expect(screen).toContain('Страница не смогла отобразиться')
    expect(screen).toContain('Забыть сохранённые данные и перезагрузить')
    expect(screen).toContain('boom')
  })
})
