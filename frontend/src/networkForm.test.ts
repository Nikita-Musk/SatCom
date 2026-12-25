import { describe, expect, it } from 'vitest'
import { defaultNetworkForm, emptyLink, emptyStation, meshPairLinks, splitModcod, toNetworkRequest, type NetworkForm } from './networkForm'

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
    const chosen = toNetworkRequest(form({ links: [emptyLink({ modcod: '8PSK 2/3', rate_mbps: '4', roll_off: '0.05' }), defaultNetworkForm.links[1]] }))
    expect(chosen.links[0].carrier).toMatchObject({ modulation: '8PSK', fec_rate: '2/3', roll_off: 0.05 })
  })

  it('sends the rates for the task rates_given and the weights for the task fill_transponder', () => {
    const fill = toNetworkRequest(form({ task: 'fill_transponder', links: [emptyLink({ rate_mbps: '2' }), emptyLink({ rate_mbps: '1' })] }))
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
    expect(() => toNetworkRequest(form({ links: [emptyLink({ rate_mbps: '' }), defaultNetworkForm.links[1]] }))).toThrow('Информационная скорость (A → B)')
  })

  it('refuses equal station names and a network without any availability', () => {
    expect(() => toNetworkRequest(form({ stations: [defaultNetworkForm.stations[0], { ...defaultNetworkForm.stations[1], name: 'A' }] }))).toThrow('различаться')
    expect(() => toNetworkRequest(form({ overall_availability_pct: '' }))).toThrow('доступность')
    const own = form({ overall_availability_pct: '', links: [emptyLink({ rate_mbps: '4', availability_pct: '99.5' }), emptyLink({ rate_mbps: '2', availability_pct: '99.9' })] })
    expect(toNetworkRequest(own).links.map((l) => l.availability_pct)).toEqual([99.5, 99.9])
  })
})

describe('the standards and the free band', () => {
  it('a direction takes the standard of the network unless it has its own', () => {
    const request = toNetworkRequest(form({ standard: 'DVB-S2X', links: [emptyLink({ rate_mbps: '4' }), emptyLink({ standard: 'DVB-S2', rate_mbps: '2' })] }))
    expect(request.links.map((l) => l.carrier.standard)).toEqual(['DVB-S2X', 'DVB-S2'])
  })

  it('refuses a standard that is not DVB-S2 or DVB-S2X', () => {
    expect(() => toNetworkRequest(form({ links: [emptyLink({ standard: 'DVB-X', rate_mbps: '4' }), defaultNetworkForm.links[1]] }))).toThrow('Стандарт (A → B)')
  })

  it('sends the free band when it is given and nothing when it is empty (the whole transponder)', () => {
    expect(toNetworkRequest(defaultNetworkForm).free_bandwidth_mhz).toBeUndefined()
    expect(toNetworkRequest(form({ free_bandwidth_mhz: '18' })).free_bandwidth_mhz).toBe(18)
    expect(() => toNetworkRequest(form({ free_bandwidth_mhz: '0' }))).toThrow('больше нуля')
    expect(() => toNetworkRequest(form({ free_bandwidth_mhz: 'abc' }))).toThrow('Свободная полоса')
  })

  it('the task of the free band sends weights, no rates', () => {
    const request = toNetworkRequest(form({ task: 'fill_transponder', free_bandwidth_mhz: '18' }))
    expect(request.free_bandwidth_mhz).toBe(18)
    expect(request.links.every((l) => l.carrier.information_rate_mbps === undefined)).toBe(true)
  })
})

describe('the BUC power limit', () => {
  it('is sent when typed and left out when empty', () => {
    expect(toNetworkRequest(defaultNetworkForm).stations[0].max_hpa_power_w).toBeUndefined()
    const limited = toNetworkRequest(form({ stations: [{ ...defaultNetworkForm.stations[0], max_hpa_power_w: '50' }, defaultNetworkForm.stations[1]] }))
    expect(limited.stations[0].max_hpa_power_w).toBe(50)
    expect(limited.stations[1].max_hpa_power_w).toBeUndefined()
  })

  it('names the field when it is not a number', () => {
    expect(() => toNetworkRequest(form({ stations: [{ ...defaultNetworkForm.stations[0], max_hpa_power_w: 'x' }, defaultNetworkForm.stations[1]] }))).toThrow('Максимальный BUC (A)')
  })
})

describe('splitModcod', () => {
  it('splits "QPSK 3/4" and the S2X names with a suffix', () => {
    expect(splitModcod('QPSK 3/4')).toEqual({ modulation: 'QPSK', fec_rate: '3/4' })
    expect(splitModcod('16APSK 3/5-L')).toEqual({ modulation: '16APSK', fec_rate: '3/5-L' })
    expect(splitModcod('')).toBeNull()
  })
})

describe('the star topology', () => {
  const starForm: NetworkForm = {
    ...defaultNetworkForm,
    topology: 'star',
    hub: 'HUB',
    stations: [
      emptyStation({ name: 'HUB', latitude: '5.0N', longitude: '35.0E', antenna_diameter_m: '3.7', station_type: 'HUB' }),
      emptyStation({ name: 'VSAT-1', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '0.9' }),
      emptyStation({ name: 'VSAT-2', latitude: '8.0N', longitude: '40.0E', antenna_diameter_m: '0.75' }),
    ],
    links: [emptyLink({ rate_mbps: '4' }), emptyLink({ rate_mbps: '2' }), emptyLink({ rate_mbps: '2' })],
  }

  it('builds the star request: the shared outbound HUB → * and one inbound per remote', () => {
    const request = toNetworkRequest(starForm)
    expect(request.topology).toBe('star')
    expect(request.hub).toBe('HUB')
    expect(request.stations.map((s) => s.name)).toEqual(['HUB', 'VSAT-1', 'VSAT-2'])
    expect(request.links.map((l) => [l.source, l.destination])).toEqual([['HUB', '*'], ['VSAT-1', 'HUB'], ['VSAT-2', 'HUB']])
    expect(request.links[0].mode).toBe('CCM')
    expect(request.links[0].carrier.information_rate_mbps).toBe(4)
    expect(request.links[0].carrier.symbol_rate_msps).toBeUndefined()
    expect(request.links.slice(1).map((l) => l.carrier.information_rate_mbps)).toEqual([2, 2])
  })

  it('sends the symbol rate and no information rate for the ACM outbound', () => {
    const request = toNetworkRequest({
      ...starForm,
      links: [{ ...starForm.links[0], mode: 'ACM', rate_mbps: '', symbol_rate_msps: '8', occupied_bandwidth_mhz: '' }, starForm.links[1], starForm.links[2]],
    })
    expect(request.links[0].mode).toBe('ACM')
    expect(request.links[0].carrier.symbol_rate_msps).toBe(8)
    expect(request.links[0].carrier.information_rate_mbps).toBeUndefined()
    // the occupied bandwidth is an alternative to the symbol rate
    const occupied = toNetworkRequest({
      ...starForm,
      links: [{ ...starForm.links[0], mode: 'ACM', rate_mbps: '', symbol_rate_msps: '', occupied_bandwidth_mhz: '10' }, starForm.links[1], starForm.links[2]],
    })
    expect(occupied.links[0].carrier.occupied_bandwidth_mhz).toBe(10)
  })

  it('refuses a star without a hub, an ACM outbound without a symbol rate and the fill task', () => {
    expect(() => toNetworkRequest({ ...starForm, hub: 'X' })).toThrow('HUB')
    expect(() => toNetworkRequest({ ...starForm, hub: '' })).toThrow('HUB')
    expect(() => toNetworkRequest({ ...starForm, links: [{ ...starForm.links[0], mode: 'ACM', rate_mbps: '', symbol_rate_msps: '', occupied_bandwidth_mhz: '' }, starForm.links[1], starForm.links[2]] })).toThrow('символьную скорость')
    expect(() => toNetworkRequest({ ...starForm, task: 'fill_transponder' })).toThrow('free band')
    // an inbound cannot be ACM: the mode field of an ordinary direction is not sent
    expect(toNetworkRequest({ ...starForm, links: [{ ...starForm.links[0], mode: 'ACM', rate_mbps: '', symbol_rate_msps: '8' }, { ...starForm.links[1], mode: 'ACM' }, starForm.links[2]] }).links[1].mode).toBeUndefined()
  })

  it('needs one inbound link per remote', () => {
    expect(() => toNetworkRequest({ ...starForm, links: [starForm.links[0]] })).toThrow('remote')
  })
})

describe('the mesh topology', () => {
  const meshStations = [
    emptyStation({ name: 'HUB', latitude: '5.0N', longitude: '35.0E', antenna_diameter_m: '3.7', station_type: 'HUB' }),
    emptyStation({ name: 'R1', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '0.9' }),
    emptyStation({ name: 'R2', latitude: '8.0N', longitude: '40.0E', antenna_diameter_m: '0.75' }),
    emptyStation({ name: 'R3', latitude: '4.0N', longitude: '33.0E', antenna_diameter_m: '1.2' }),
  ]

  it('meshPairLinks builds every unordered pair of the participants (remotes only for via_hub)', () => {
    const oneHop = meshPairLinks(meshStations.slice(1), 'one_hop', '', emptyLink({ rate_mbps: '2' }))
    expect(oneHop.map((l) => [l.source, l.destination])).toEqual([['R1', 'R2'], ['R1', 'R3'], ['R2', 'R3']])
    const viaHub = meshPairLinks(meshStations, 'via_hub', 'HUB', emptyLink({ rate_mbps: '2' }))
    expect(viaHub.map((l) => [l.source, l.destination])).toEqual([['R1', 'R2'], ['R1', 'R3'], ['R2', 'R3']])
  })

  it('builds the one-hop request with the chosen pairs and without a hub', () => {
    const request = toNetworkRequest({
      ...defaultNetworkForm,
      topology: 'mesh',
      mesh_mode: 'one_hop',
      stations: meshStations.slice(1),
      links: [
        emptyLink({ rate_mbps: '2', modcod: 'QPSK 3/4', source: 'R1', destination: 'R2' }),
        emptyLink({ rate_mbps: '3', source: 'R3', destination: 'R1' }),
      ],
    })
    expect(request.topology).toBe('mesh')
    expect(request.mesh_mode).toBe('one_hop')
    expect(request.hub).toBeUndefined()
    expect(request.links.map((l) => [l.source, l.destination])).toEqual([['R1', 'R2'], ['R3', 'R1']])
    expect(request.links[0].carrier).toMatchObject({ modulation: 'QPSK', fec_rate: '3/4', information_rate_mbps: 2 })
  })

  it('builds the via_hub request with the hub and remote-to-remote pairs', () => {
    const request = toNetworkRequest({
      ...defaultNetworkForm,
      topology: 'mesh',
      mesh_mode: 'via_hub',
      hub: 'HUB',
      stations: meshStations,
      links: [emptyLink({ rate_mbps: '2', source: 'R1', destination: 'R2' })],
    })
    expect(request.topology).toBe('mesh')
    expect(request.mesh_mode).toBe('via_hub')
    expect(request.hub).toBe('HUB')
    expect(request.links.map((l) => [l.source, l.destination])).toEqual([['R1', 'R2']])
  })

  it('sends weights for the one-hop fill_transponder task', () => {
    const request = toNetworkRequest({
      ...defaultNetworkForm,
      topology: 'mesh',
      mesh_mode: 'one_hop',
      task: 'fill_transponder',
      free_bandwidth_mhz: '18',
      stations: meshStations.slice(1),
      links: [emptyLink({ rate_mbps: '2', source: 'R1', destination: 'R2' })],
    })
    expect(request.task).toBe('fill_transponder')
    expect(request.links[0].weight).toBe(2)
    expect(request.links[0].carrier.information_rate_mbps).toBeUndefined()
  })

  it('refuses bad hubs, pairs and tasks with a clear message', () => {
    const base: NetworkForm = {
      ...defaultNetworkForm,
      topology: 'mesh',
      mesh_mode: 'via_hub',
      hub: 'HUB',
      stations: meshStations,
      links: [emptyLink({ rate_mbps: '2', source: 'R1', destination: 'R2' })],
    }
    expect(() => toNetworkRequest({ ...base, hub: '' })).toThrow('HUB')
    expect(() => toNetworkRequest({ ...base, hub: 'MISSING' })).toThrow('HUB')
    expect(() => toNetworkRequest({ ...base, task: 'fill_transponder' })).toThrow('free band')
    expect(() => toNetworkRequest({ ...base, links: [emptyLink({ rate_mbps: '2', source: 'R1', destination: 'HUB' })] })).toThrow('без HUB')
    expect(() => toNetworkRequest({ ...base, links: [emptyLink({ rate_mbps: '2', source: 'R1', destination: 'R1' })] })).toThrow('разные станции')
    expect(() => toNetworkRequest({ ...base, links: [emptyLink({ rate_mbps: '2', source: 'R1', destination: '' })] })).toThrow('существующие станции')
    expect(() => toNetworkRequest({ ...base, links: [] })).toThrow('хотя бы одну пару')
    // the one-hop mesh must not carry a HUB, even if a hub name is left in the form field
    const oneHop = toNetworkRequest({ ...base, mesh_mode: 'one_hop' })
    expect(oneHop.hub).toBeUndefined()
  })
})

describe('the cnc topology', () => {
  const cncForm: NetworkForm = {
    ...defaultNetworkForm,
    topology: 'cnc',
    stations: [
      emptyStation({ name: 'A', latitude: '5.0N', longitude: '35.0E', antenna_diameter_m: '1.8', tx_frequency_ghz: '14.2', rx_frequency_ghz: '11.5' }),
      emptyStation({ name: 'B', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '1.5', tx_frequency_ghz: '14.2', rx_frequency_ghz: '11.5' }),
    ],
    links: [emptyLink({ rate_mbps: '4' }), emptyLink({ rate_mbps: '2' })],
  }

  it('builds the pair A ↔ B on one frequency without hub or mesh_mode', () => {
    const request = toNetworkRequest(cncForm)
    expect(request.topology).toBe('cnc')
    expect(request.task).toBe('rates_given')
    expect(request.hub).toBeUndefined()
    expect(request.mesh_mode).toBeUndefined()
    expect(request.stations.map((s) => [s.tx_frequency_ghz, s.rx_frequency_ghz])).toEqual([[14.2, 11.5], [14.2, 11.5]])
    expect(request.links.map((l) => [l.source, l.destination, l.carrier.information_rate_mbps])).toEqual([
      ['A', 'B', 4],
      ['B', 'A', 2],
    ])
  })

  it('sends a single direction when the reverse one is not added', () => {
    const request = toNetworkRequest({ ...cncForm, links: [cncForm.links[0]] })
    expect(request.links.map((l) => [l.source, l.destination])).toEqual([['A', 'B']])
  })

  it('refuses different frequencies, the fill task, extra stations or too many links', () => {
    const differentTx = { ...cncForm, stations: [cncForm.stations[0], { ...cncForm.stations[1], tx_frequency_ghz: '14.3' }] }
    const differentRx = { ...cncForm, stations: [cncForm.stations[0], { ...cncForm.stations[1], rx_frequency_ghz: '11.6' }] }
    expect(() => toNetworkRequest(differentTx)).toThrow('одной частоте')
    expect(() => toNetworkRequest(differentRx)).toThrow('одной частоте')
    expect(() => toNetworkRequest({ ...cncForm, task: 'fill_transponder' })).toThrow('free band')
    expect(() => toNetworkRequest({ ...cncForm, stations: [...cncForm.stations, { ...cncForm.stations[0], name: 'C' }] })).toThrow('две станции')
    expect(() => toNetworkRequest({ ...cncForm, links: [] })).toThrow('одно или два направления')
    expect(() => toNetworkRequest({ ...cncForm, links: [...cncForm.links, cncForm.links[0]] })).toThrow('одно или два направления')
  })
})
