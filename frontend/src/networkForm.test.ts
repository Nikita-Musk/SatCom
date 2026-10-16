import { describe, expect, it } from 'vitest'
import { defaultNetworkForm, splitModcod, toNetworkRequest, type NetworkForm } from './networkForm'

const form = (change: Partial<NetworkForm> = {}): NetworkForm => ({ ...defaultNetworkForm, ...change })

describe('toNetworkRequest', () => {
  it('builds the point-to-point request of the default form: two stations, two directions, the rates given', () => {
    const request = toNetworkRequest(defaultNetworkForm)
    expect(request.topology).toBe('point_to_point')
    expect(request.task).toBe('rates_given')
    expect(request.stations.map((s) => s.name)).toEqual(['A', 'B'])
    expect(request.stations[0]).toMatchObject({ latitude_deg: 5, longitude_deg: 35, antenna_diameter_m: 1.2, tx_frequency_ghz: 14.2, rx_frequency_ghz: 11.5 })
    expect(request.links.map((l) => [l.source, l.destination])).toEqual([['A', 'B'], ['B', 'A']])
    expect(request.links.map((l) => l.carrier.information_rate_mbps)).toEqual([4, 2])
    expect(request.availability.overall_pct).toBe(99.5)
  })

  it('leaves the ModCod and the roll-off to the program when they are empty (AUTO) and sends them when chosen', () => {
    const auto = toNetworkRequest(defaultNetworkForm)
    expect(auto.links[0].carrier.modulation).toBeUndefined()
    expect(auto.links[0].carrier.fec_rate).toBeUndefined()
    expect(auto.links[0].carrier.roll_off).toBeUndefined()
    const chosen = toNetworkRequest(form({ links: [{ modcod: '8PSK 2/3', rate_mbps: '4', roll_off: '0.05', availability_pct: '' }, defaultNetworkForm.links[1]] }))
    expect(chosen.links[0].carrier).toMatchObject({ modulation: '8PSK', fec_rate: '2/3', roll_off: 0.05 })
  })

  it('sends the rates for the task rates_given and the weights for the task fill_transponder', () => {
    const fill = toNetworkRequest(form({ task: 'fill_transponder', links: [{ modcod: '', rate_mbps: '2', roll_off: '', availability_pct: '' }, { modcod: '', rate_mbps: '1', roll_off: '', availability_pct: '' }] }))
    expect(fill.links.map((l) => l.weight)).toEqual([2, 1])
    expect(fill.links.every((l) => l.carrier.information_rate_mbps === undefined)).toBe(true)
  })

  it('keeps the optional values of a station undefined when empty and sends the typed ones', () => {
    const plain = toNetworkRequest(defaultNetworkForm).stations[0]
    expect(plain.hpa_power_w).toBeUndefined()
    expect(plain.station_type).toBeUndefined()
    const typed = toNetworkRequest(form({ stations: [{ ...defaultNetworkForm.stations[0], hpa_power_w: '25', station_type: 'HUB' }, defaultNetworkForm.stations[1]] })).stations[0]
    expect(typed).toMatchObject({ hpa_power_w: 25, station_type: 'HUB' })
  })

  it('sends a typed back-off of the transponder and nothing when it is left to the program', () => {
    expect(toNetworkRequest(defaultNetworkForm).satellite.transponder.obo_total_db).toBeUndefined()
    expect(toNetworkRequest(form({ obo_total_db: '3' })).satellite.transponder.obo_total_db).toBe(3)
  })

  it('names the field that is empty or not a number', () => {
    expect(() => toNetworkRequest(form({ stations: [{ ...defaultNetworkForm.stations[0], antenna_diameter_m: '' }, defaultNetworkForm.stations[1]] }))).toThrow('Диаметр антенны (A)')
    expect(() => toNetworkRequest(form({ sfd_reference_dbw_m2: 'abc' }))).toThrow('SFD reference')
    expect(() => toNetworkRequest(form({ links: [{ modcod: '', rate_mbps: '', roll_off: '', availability_pct: '' }, defaultNetworkForm.links[1]] }))).toThrow('Информационная скорость (A → B)')
  })

  it('refuses equal station names and a network without any availability', () => {
    expect(() => toNetworkRequest(form({ stations: [defaultNetworkForm.stations[0], { ...defaultNetworkForm.stations[1], name: 'A' }] }))).toThrow('различаться')
    expect(() => toNetworkRequest(form({ overall_availability_pct: '' }))).toThrow('доступность')
    const own = form({ overall_availability_pct: '', links: [{ modcod: '', rate_mbps: '4', roll_off: '', availability_pct: '99.5' }, { modcod: '', rate_mbps: '2', roll_off: '', availability_pct: '99.9' }] })
    expect(toNetworkRequest(own).links.map((l) => l.availability_pct)).toEqual([99.5, 99.9])
  })
})

describe('splitModcod', () => {
  it('splits "QPSK 3/4" and the S2X names with a suffix', () => {
    expect(splitModcod('QPSK 3/4')).toEqual({ modulation: 'QPSK', fec_rate: '3/4' })
    expect(splitModcod('16APSK 3/5-L')).toEqual({ modulation: '16APSK', fec_rate: '3/5-L' })
    expect(splitModcod('')).toBeNull()
  })
})
