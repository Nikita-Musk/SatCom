import { coordinate, optional, required } from './budgetForm'
import type {
  MeshMode,
  NetworkCarrierParams,
  NetworkLinkParams,
  NetworkRequest,
  NetworkStationParams,
  NetworkTask,
  OutboundMode,
  Topology,
} from './networkTypes'

/** Everything the user types for a station, as strings (empty optional = AUTO). */
export interface NetworkStationForm {
  name: string
  latitude: string
  longitude: string
  antenna_diameter_m: string
  tx_frequency_ghz: string
  rx_frequency_ghz: string
  station_type: string // '' = AUTO (VSAT)
  antenna_efficiency: string
  hpa_power_w: string // empty: the power is sized
  max_hpa_power_w: string // empty: no limit of the BUC power; it steers only the choice
  coupling_loss_db: string
  mispoint_loss_db: string
  antenna_noise_temperature_k: string
  lnb_noise_figure_db: string
}

/** One direction: the carrier sent by the first station to the second one. */
export interface NetworkLinkForm {
  standard: string // '' = the standard of the network
  modcod: string // '' = AUTO (balanced), else "QPSK 3/4"
  rate_mbps: string // task rates_given: information rate; task fill_transponder: the weight in the ratio of the rates
  symbol_rate_msps: string // star outbound in the ACM mode: symbol rate instead of the information rate
  occupied_bandwidth_mhz: string // star outbound in the ACM mode: alternative to the symbol rate
  mode: string // star outbound: 'CCM' (default) or 'ACM'; other directions are always CCM
  roll_off: string // '' = AUTO (0.20)
  availability_pct: string // '' = the one of the network
  source: string // mesh only: the sending station of the pair ('' for the other topologies)
  destination: string // mesh only: the receiving station of the pair
}

export const emptyLink = (over: Partial<NetworkLinkForm> = {}): NetworkLinkForm => ({
  standard: '',
  modcod: '',
  rate_mbps: '',
  symbol_rate_msps: '',
  occupied_bandwidth_mhz: '',
  mode: 'CCM',
  roll_off: '',
  availability_pct: '',
  source: '',
  destination: '',
  ...over,
})

export interface NetworkForm {
  topology: Topology
  task: NetworkTask
  mesh_mode: MeshMode // mesh only: direct pair or two hops through the HUB
  free_bandwidth_mhz: string // '' = the whole transponder
  satellite_longitude: string
  sfd_reference_dbw_m2: string
  g_over_t_uplink_db_k: string
  eirp_saturation_dbw: string
  bandwidth_mhz: string
  transponder_type: string // '' = AUTO (TWTA)
  obo_total_db: string // '' = the balanced operating point is found
  standard: string
  modem_id: string
  overall_availability_pct: string
  rainfall_map: string
  hub: string // star: the name of the HUB station; remotes are all the other stations
  stations: NetworkStationForm[]
  links: NetworkLinkForm[] // [0] — outbound (source → destination); for the star: [0] = HUB → *, [1..] = inbound of each remote
}

export const emptyStation = (over: Partial<NetworkStationForm>): NetworkStationForm => ({
  name: '',
  latitude: '',
  longitude: '',
  antenna_diameter_m: '',
  tx_frequency_ghz: '14.2',
  rx_frequency_ghz: '11.5',
  station_type: '',
  antenna_efficiency: '',
  hpa_power_w: '',
  max_hpa_power_w: '',
  coupling_loss_db: '',
  mispoint_loss_db: '',
  antenna_noise_temperature_k: '',
  lnb_noise_figure_db: '',
  ...over,
})

export const defaultNetworkForm: NetworkForm = {
  topology: 'point_to_point',
  task: 'rates_given',
  mesh_mode: 'one_hop',
  free_bandwidth_mhz: '',
  satellite_longitude: '42.0E',
  sfd_reference_dbw_m2: '-85',
  g_over_t_uplink_db_k: '2.5',
  eirp_saturation_dbw: '49',
  bandwidth_mhz: '36',
  transponder_type: '',
  obo_total_db: '',
  standard: 'DVB-S2',
  modem_id: '',
  overall_availability_pct: '99.5',
  rainfall_map: 'ITU-R P.837-6',
  hub: 'A',
  stations: [
    emptyStation({ name: 'A', latitude: '5.0N', longitude: '35.0E', antenna_diameter_m: '1.2' }),
    emptyStation({ name: 'B', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '0.9' }),
  ],
  links: [emptyLink({ rate_mbps: '4' }), emptyLink({ rate_mbps: '2' })],
}

export const TASK_CHOICES: [NetworkTask, string][] = [
  ['rates_given', 'A. Rates given: find the ModCods, powers and the least transponder resources (balanced)'],
  ['fill_transponder', 'B. Free band given: find the highest rates (in the ratio you give), balanced'],
]

export const TOPOLOGY_CHOICES: [Topology, string][] = [
  ['point_to_point', 'Точка–точка (дуплекс через один транспондер)'],
  ['star', 'Звезда: общий outbound HUB → remotes, входящие SCPC'],
  ['cnc', 'CnC: несущая в несущей (пара A ↔ B на одной частоте)'],
  ['mesh', 'Mesh: пары удалённых станций (один хоп или через HUB)'],
]

export const MESH_MODE_CHOICES: [MeshMode, string][] = [
  ['one_hop', 'Один хоп: прямая несущая i → j'],
  ['via_hub', 'Через HUB: i → HUB и HUB → j'],
]

/** The default pairs of a mesh: every unordered pair of the stations that take part (remotes only for via_hub). */
export function meshPairLinks(stations: NetworkStationForm[], mode: MeshMode, hub: string, template: NetworkLinkForm): NetworkLinkForm[] {
  const names = stations.map((s) => s.name.trim()).filter((name) => name !== '')
  const endpoints = mode === 'via_hub' ? names.filter((name) => name !== hub) : names
  const pairs: NetworkLinkForm[] = []
  for (let i = 0; i < endpoints.length; i++) {
    for (let j = i + 1; j < endpoints.length; j++) {
      pairs.push({ ...template, source: endpoints[i], destination: endpoints[j] })
    }
  }
  return pairs
}

export const OUTBOUND_MODE_CHOICES: [OutboundMode, string][] = [
  ['CCM', 'CCM — один ModCod, который закрывает все remotes'],
  ['ACM', 'ACM — ModCod выбирается под каждый remote'],
]

/** The labels of the rate field depend on the task. */
export const rateLabel = (task: NetworkTask) => (task === 'rates_given' ? 'Информационная скорость' : 'Вес (доля скорости)')

function station(f: NetworkStationForm, index: number): NetworkStationParams {
  const name = f.name.trim()
  if (name === '') throw new Error(`Станция ${index + 1}: укажите название`)
  const label = (text: string) => `${text} (${name})`
  const type = f.station_type
  if (type !== '' && type !== 'VSAT' && type !== 'HUB' && type !== 'DEFAULT') throw new Error(`Тип станции (${name}) не распознан`)
  return {
    name,
    latitude_deg: coordinate(f.latitude, 'lat', label('Широта')),
    longitude_deg: coordinate(f.longitude, 'lon', label('Долгота')),
    antenna_diameter_m: required(f.antenna_diameter_m, label('Диаметр антенны')),
    tx_frequency_ghz: required(f.tx_frequency_ghz, label('Частота передачи')),
    rx_frequency_ghz: required(f.rx_frequency_ghz, label('Частота приёма')),
    station_type: type === '' ? undefined : type,
    antenna_efficiency: optional(f.antenna_efficiency, label('КПД антенны')),
    hpa_power_w: optional(f.hpa_power_w, label('Мощность HPA')),
    max_hpa_power_w: optional(f.max_hpa_power_w, label('Максимальный BUC')),
    coupling_loss_db: optional(f.coupling_loss_db, label('Coupling loss')),
    mispoint_loss_db: optional(f.mispoint_loss_db, label('Antenna mispoint')),
    antenna_noise_temperature_k: optional(f.antenna_noise_temperature_k, label('Шум антенны')),
    lnb_noise_figure_db: optional(f.lnb_noise_figure_db, label('Шум-фактор LNB')),
  }
}

/** "QPSK 3/4" → the modulation and the code rate; the code rate is what follows the first space. */
export function splitModcod(value: string): { modulation: string; fec_rate: string } | null {
  const at = value.indexOf(' ')
  return value === '' || at < 0 ? null : { modulation: value.slice(0, at), fec_rate: value.slice(at + 1) }
}

function link(f: NetworkLinkForm, source: string, destination: string, form: NetworkForm): NetworkLinkParams {
  const direction = `${source} → ${destination}`
  const chosen = f.standard === '' ? form.standard : f.standard
  if (chosen !== 'DVB-S2' && chosen !== 'DVB-S2X') throw new Error(`Стандарт (${direction}) не распознан`)
  const standard = chosen
  const modcod = splitModcod(f.modcod)
  const carrier: NetworkCarrierParams = {
    standard,
    modem_id: form.modem_id === '' ? undefined : Number(form.modem_id),
    ...(modcod ?? {}),
    roll_off: optional(f.roll_off, `Roll-off (${direction})`),
  }
  const value = required(f.rate_mbps, `${rateLabel(form.task)} (${direction})`)
  if (value <= 0) throw new Error(`${rateLabel(form.task)} (${direction}) должна быть больше нуля`)
  if (form.task === 'rates_given') carrier.information_rate_mbps = value
  return {
    source,
    destination,
    carrier,
    availability_pct: optional(f.availability_pct, `Доступность (${direction})`),
    weight: form.task === 'fill_transponder' ? value : undefined,
  }
}

/** The shared star outbound HUB → *: in the CCM mode one constant ModCod closes every remote, in the ACM mode the ModCod is picked per remote. */
function outbound(f: NetworkLinkForm, hub: string, form: NetworkForm): NetworkLinkParams {
  const chosen = f.standard === '' ? form.standard : f.standard
  if (chosen !== 'DVB-S2' && chosen !== 'DVB-S2X') throw new Error('Стандарт (HUB → *) не распознан')
  const modcod = splitModcod(f.modcod)
  const carrier: NetworkCarrierParams = {
    standard: chosen,
    modem_id: form.modem_id === '' ? undefined : Number(form.modem_id),
    ...(modcod ?? {}),
    roll_off: optional(f.roll_off, 'Roll-off (HUB → *)'),
  }
  const mode: OutboundMode = f.mode === 'ACM' ? 'ACM' : 'CCM'
  if (mode === 'CCM') {
    const value = required(f.rate_mbps, 'Информационная скорость (HUB → *)')
    if (value <= 0) throw new Error('Информационная скорость (HUB → *) должна быть больше нуля')
    carrier.information_rate_mbps = value
  } else {
    const symbolRate = optional(f.symbol_rate_msps, 'Символьная скорость (HUB → *)')
    const occupied = optional(f.occupied_bandwidth_mhz, 'Занимаемая полоса (HUB → *)')
    if (symbolRate === undefined && occupied === undefined) {
      throw new Error('ACM-исходящий: укажите символьную скорость или занимаемую полосу')
    }
    if (symbolRate !== undefined && symbolRate <= 0) throw new Error('Символьная скорость (HUB → *) должна быть больше нуля')
    if (occupied !== undefined && occupied <= 0) throw new Error('Занимаемая полоса (HUB → *) должна быть больше нуля')
    carrier.symbol_rate_msps = symbolRate
    carrier.occupied_bandwidth_mhz = occupied
  }
  return {
    source: hub,
    destination: '*',
    carrier,
    mode,
    availability_pct: optional(f.availability_pct, 'Доступность (HUB → *)'),
  }
}

function checkAvailability(overall: number | undefined, links: NetworkLinkParams[]) {
  if (overall === undefined && links.some((l) => l.availability_pct === undefined)) {
    throw new Error('Укажите общую доступность или доступность каждого направления')
  }
}

/** Builds the request of /api/v1/network/calculate; throws an Error that names the field when a required one is empty or not a number. */
export function toNetworkRequest(f: NetworkForm): NetworkRequest {
  const stations = f.stations.map((stationForm, index) => station(stationForm, index))
  const names = stations.map((s) => s.name)
  if (new Set(names).size !== names.length) throw new Error('Названия станций должны различаться')
  const overall = optional(f.overall_availability_pct, 'Общая доступность')
  if (f.standard !== 'DVB-S2' && f.standard !== 'DVB-S2X') throw new Error('Поле «Стандарт ModCod» обязательно: выберите DVB-S2 или DVB-S2X')
  const freeBand = optional(f.free_bandwidth_mhz, 'Свободная полоса')
  if (freeBand !== undefined && freeBand <= 0) throw new Error('Свободная полоса должна быть больше нуля')
  const satellite = {
    longitude_deg: coordinate(f.satellite_longitude, 'lon', 'Долгота спутника'),
    transponder: {
      type: f.transponder_type === '' ? undefined : f.transponder_type,
      sfd_reference_dbw_m2: required(f.sfd_reference_dbw_m2, 'SFD reference'),
      g_over_t_uplink_db_k: required(f.g_over_t_uplink_db_k, 'G/T спутника (приём)'),
      eirp_saturation_dbw: required(f.eirp_saturation_dbw, 'EIRP насыщения'),
      bandwidth_mhz: required(f.bandwidth_mhz, 'Полоса транспондера'),
      obo_total_db: optional(f.obo_total_db, 'Output back-off транспондера'),
    },
  }
  const availability = { overall_pct: overall }
  if (f.topology === 'star') {
    if (f.task === 'fill_transponder') throw new Error('Задача «B. free band given» для звезды пока не доступна — выберите «A. rates given»')
    const hub = f.hub.trim()
    if (hub === '' || !names.includes(hub)) throw new Error('HUB (центр звезды): выберите одну из станций сети')
    const remotes = stations.filter((s) => s.name !== hub)
    if (stations.length < 2 || remotes.length === 0) throw new Error('Звезда: нужны HUB и хотя бы одна удалённая станция')
    if (f.links.length < remotes.length + 1) throw new Error('Звезда: не хватает направлений (исходящее HUB → * и по входящему на каждый remote)')
    const links = [outbound(f.links[0], hub, f), ...remotes.map((remote, i) => link(f.links[i + 1], remote.name, hub, f))]
    checkAvailability(overall, links)
    return {
      topology: 'star',
      task: f.task,
      free_bandwidth_mhz: freeBand,
      hub,
      satellite,
      stations,
      links,
      availability,
      rainfall_map: f.rainfall_map,
    }
  }
  if (f.topology === 'mesh') {
    const meshMode: MeshMode = f.mesh_mode === 'via_hub' ? 'via_hub' : 'one_hop'
    const hub = f.hub.trim()
    if (meshMode === 'via_hub') {
      if (f.task === 'fill_transponder') throw new Error('Задача «B. free band given» для mesh через HUB пока не доступна — выберите «A. rates given»')
      if (hub === '' || !names.includes(hub)) throw new Error('HUB (ретранслятор mesh): выберите одну из станций сети')
    }
    if (f.links.length < 1) throw new Error('Mesh: добавьте хотя бы одну пару станций')
    const links = f.links.map((l) => {
      const source = l.source.trim()
      const destination = l.destination.trim()
      if (!names.includes(source) || !names.includes(destination)) throw new Error('Mesh: в каждой паре выберите существующие станции')
      if (source === destination) throw new Error(`Mesh: пара ${source} должна связывать две разные станции`)
      if (meshMode === 'via_hub' && (source === hub || destination === hub)) {
        throw new Error('В mesh через HUB пары задаются между удалёнными станциями без HUB (ретранслятор задаётся полем HUB)')
      }
      return link(l, source, destination, f)
    })
    checkAvailability(overall, links)
    return {
      topology: 'mesh',
      task: f.task,
      mesh_mode: meshMode,
      ...(meshMode === 'via_hub' ? { hub } : {}),
      free_bandwidth_mhz: freeBand,
      satellite,
      stations,
      links,
      availability,
      rainfall_map: f.rainfall_map,
    }
  }
  if (f.topology === 'cnc') {
    if (f.task === 'fill_transponder') throw new Error('Задача «B. free band given» для CnC пока не доступна — выберите «A. rates given»')
    if (stations.length !== 2) throw new Error('CnC: пара — это ровно две станции')
    const [a, b] = [stations[0], stations[1]]
    if (a.tx_frequency_ghz !== b.tx_frequency_ghz || a.rx_frequency_ghz !== b.rx_frequency_ghz) {
      throw new Error('CnC работает на одной частоте: частоты передачи и приёма у обеих станций должны совпадать')
    }
    if (f.links.length < 1 || f.links.length > 2) throw new Error('CnC: укажите одно или два направления (A → B и, при необходимости, B → A)')
    const links = [link(f.links[0], a.name, b.name, f), ...(f.links[1] ? [link(f.links[1], b.name, a.name, f)] : [])]
    checkAvailability(overall, links)
    return {
      topology: 'cnc',
      task: f.task,
      free_bandwidth_mhz: freeBand,
      satellite,
      stations: [a, b],
      links,
      availability,
      rainfall_map: f.rainfall_map,
    }
  }
  if (stations.length < 2) throw new Error('Нужны две станции')
  const [a, b] = [stations[0], stations[1]]
  if (f.links.length < 2) throw new Error('Нужны два направления')
  const links = [link(f.links[0], a.name, b.name, f), link(f.links[1], b.name, a.name, f)]
  checkAvailability(overall, links)
  return {
    topology: 'point_to_point',
    task: f.task,
    free_bandwidth_mhz: freeBand,
    satellite,
    stations: [a, b],
    links,
    availability,
    rainfall_map: f.rainfall_map,
  }
}

