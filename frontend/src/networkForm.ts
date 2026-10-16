import { coordinate, optional, required } from './budgetForm'
import type { NetworkCarrierParams, NetworkLinkParams, NetworkRequest, NetworkStationParams, NetworkTask } from './networkTypes'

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
  roll_off: string // '' = AUTO (0.20)
  availability_pct: string // '' = the one of the network
}

export interface NetworkForm {
  task: NetworkTask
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
  stations: [NetworkStationForm, NetworkStationForm]
  links: [NetworkLinkForm, NetworkLinkForm]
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
  task: 'rates_given',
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
  rainfall_map: 'ITU-R P.837-7',
  stations: [
    emptyStation({ name: 'A', latitude: '5.0N', longitude: '35.0E', antenna_diameter_m: '1.2' }),
    emptyStation({ name: 'B', latitude: '6.0N', longitude: '37.0E', antenna_diameter_m: '0.9' }),
  ],
  links: [
    { standard: '', modcod: '', rate_mbps: '4', roll_off: '', availability_pct: '' },
    { standard: '', modcod: '', rate_mbps: '2', roll_off: '', availability_pct: '' },
  ],
}

export const TASK_CHOICES: [NetworkTask, string][] = [
  ['rates_given', 'A. Rates given: find the ModCods, powers and the least transponder resources (balanced)'],
  ['fill_transponder', 'B. Free band given: find the highest rates (in the ratio you give), balanced'],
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
    max_hpa_power_w: optional(f.max_hpa_power_w, label('Лимит мощности BUC')),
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

/** Builds the request of /api/v1/network/calculate; throws an Error that names the field when a required one is empty or not a number. */
export function toNetworkRequest(f: NetworkForm): NetworkRequest {
  const [a, b] = [station(f.stations[0], 0), station(f.stations[1], 1)]
  if (a.name === b.name) throw new Error('Названия станций должны различаться')
  const overall = optional(f.overall_availability_pct, 'Общая доступность')
  const links = [link(f.links[0], a.name, b.name, f), link(f.links[1], b.name, a.name, f)]
  if (overall === undefined && links.some((l) => l.availability_pct === undefined)) {
    throw new Error('Укажите общую доступность или доступность каждого направления')
  }
  if (f.standard !== 'DVB-S2' && f.standard !== 'DVB-S2X') throw new Error('Поле «Стандарт ModCod» обязательно: выберите DVB-S2 или DVB-S2X')
  const freeBand = optional(f.free_bandwidth_mhz, 'Свободная полоса')
  if (freeBand !== undefined && freeBand <= 0) throw new Error('Свободная полоса должна быть больше нуля')
  return {
    topology: 'point_to_point',
    task: f.task,
    free_bandwidth_mhz: freeBand,
    satellite: {
      longitude_deg: coordinate(f.satellite_longitude, 'lon', 'Долгота спутника'),
      transponder: {
        type: f.transponder_type === '' ? undefined : f.transponder_type,
        sfd_reference_dbw_m2: required(f.sfd_reference_dbw_m2, 'SFD reference'),
        g_over_t_uplink_db_k: required(f.g_over_t_uplink_db_k, 'G/T спутника (приём)'),
        eirp_saturation_dbw: required(f.eirp_saturation_dbw, 'EIRP насыщения'),
        bandwidth_mhz: required(f.bandwidth_mhz, 'Полоса транспондера'),
        obo_total_db: optional(f.obo_total_db, 'Output back-off транспондера'),
      },
    },
    stations: [a, b],
    links,
    availability: { overall_pct: overall },
    rainfall_map: f.rainfall_map,
  }
}

