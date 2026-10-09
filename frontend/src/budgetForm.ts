import { parseCoordinate, type Axis } from './coordinates'
import type { BudgetRequest, BudgetSite, SolveFor } from './budgetTypes'

export type PowerMode = 'sized' | 'eirp' | 'hpa_power'
export type RateKind = 'information_rate' | 'symbol_rate' | 'occupied_bandwidth'
export type SolveChoice = 'none' | SolveFor

export interface SiteForm {
  latitude: string
  longitude: string
  altitude_m: string
  frequency_ghz: string
  polarization_tilt_deg: string
  antenna_diameter_m: string
  antenna_efficiency: string // 0–1
  antenna_gain_dbi: string // '' — считать по диаметру и КПД
  coupling_loss_db: string
  mispoint_loss_db: string
  other_losses_db: string
}

export interface DensityForm {
  adjacent_channel_dbhz: string
  adjacent_satellite_dbhz: string
  co_channel_dbhz: string
}

/** Все поля — строки, чтобы можно было спокойно печатать «1.» и «-». */
export interface BudgetForm {
  uplink: SiteForm
  uplink_density: DensityForm
  hpa_c_over_imo_dbhz: string
  hpa_type: string
  hpa_output_backoff_db: string // '' — автоматически по ModCod
  power_control_db: string
  carriers_per_hpa: string
  power_mode: PowerMode
  power_value: string // EIRP, дБВт или мощность HPA, Вт — по режиму

  downlink: SiteForm
  downlink_density: DensityForm
  antenna_noise_temperature_k: string
  lnb_kind: 'noise_figure' | 'temperature'
  lnb_value: string
  reference_temperature_k: string
  mean_radiating_temperature_k: string // '' — по карте P.1510

  satellite_longitude: string
  transponder_type: string
  sfd_reference_dbw_m2: string
  g_over_t_reference_db_k: string
  g_over_t_uplink_db_k: string
  attenuator_pad_db: string
  eirp_saturation_dbw: string
  bandwidth_mhz: string
  ibo_total_db: string // '' — автоматически
  obo_total_db: string // '' — автоматически (по IBO или по ModCod)
  c_over_im_db: string // '' — интермодуляции нет (одна несущая)

  modem_id: string
  modulation: string
  fec_rate: string
  rate_kind: RateKind
  rate_value: string // Мбит/с, Мбод или МГц — по rate_kind (для поиска скорости может быть пустым)
  overhead_pct: string
  spreading_gain_db: string
  roll_off: string
  spacing_factor: string
  allocation_step_mhz: string
  implementation_loss_db: string
  system_margin_db: string

  overall_availability_pct: string
  uplink_availability_pct: string // '' — подбирается
  rainfall_map: string

  solve_for: SolveChoice
}

export const RAINFALL_MAPS = ['ITU-R P.837-7', 'ITU-R P.837-6']
export const AMPLIFIER_TYPES = ['TWTA', 'SSPA']

const densities: DensityForm = { adjacent_channel_dbhz: '142', adjacent_satellite_dbhz: '110', co_channel_dbhz: '115' }

/** Синтетический пример (не данные какого-либо реального спутника). */
export const defaultBudgetForm: BudgetForm = {
  uplink: {
    latitude: '5.0N',
    longitude: '35.0E',
    altitude_m: '100',
    frequency_ghz: '14.2',
    polarization_tilt_deg: '45',
    antenna_diameter_m: '3.7',
    antenna_efficiency: '0.65',
    antenna_gain_dbi: '',
    coupling_loss_db: '0.3',
    mispoint_loss_db: '0.5',
    other_losses_db: '0',
  },
  uplink_density: { ...densities },
  hpa_c_over_imo_dbhz: '140',
  hpa_type: 'TWTA',
  hpa_output_backoff_db: '',
  power_control_db: '0',
  carriers_per_hpa: '1',
  power_mode: 'sized',
  power_value: '',

  downlink: {
    latitude: '6.0N',
    longitude: '37.0E',
    altitude_m: '50',
    frequency_ghz: '11.5',
    polarization_tilt_deg: '45',
    antenna_diameter_m: '2.4',
    antenna_efficiency: '0.65',
    antenna_gain_dbi: '',
    coupling_loss_db: '0.2',
    mispoint_loss_db: '0.4',
    other_losses_db: '0',
  },
  downlink_density: { ...densities },
  antenna_noise_temperature_k: '50',
  lnb_kind: 'noise_figure',
  lnb_value: '1.2',
  reference_temperature_k: '290',
  mean_radiating_temperature_k: '',

  satellite_longitude: '42.0E',
  transponder_type: 'TWTA',
  sfd_reference_dbw_m2: '-85',
  g_over_t_reference_db_k: '0',
  g_over_t_uplink_db_k: '2.5',
  attenuator_pad_db: '0',
  eirp_saturation_dbw: '49',
  bandwidth_mhz: '36',
  ibo_total_db: '',
  obo_total_db: '',
  c_over_im_db: '',

  modem_id: '',
  modulation: 'QPSK',
  fec_rate: '3/4',
  rate_kind: 'information_rate',
  rate_value: '10',
  overhead_pct: '0',
  spreading_gain_db: '0',
  roll_off: '0.2',
  spacing_factor: '1.3',
  allocation_step_mhz: '0.01',
  implementation_loss_db: '0',
  system_margin_db: '1',

  overall_availability_pct: '99.5',
  uplink_availability_pct: '',
  rainfall_map: 'ITU-R P.837-7',

  solve_for: 'none',
}

function num(value: string, label: string): number {
  const parsed = Number(value.trim().replace(',', '.'))
  if (value.trim() === '' || !Number.isFinite(parsed)) throw new Error(`Поле «${label}» должно быть числом`)
  return parsed
}

function optional(value: string, label: string): number | undefined {
  return value.trim() === '' ? undefined : num(value, label)
}

function coordinate(value: string, axis: Axis, label: string): number {
  const result = parseCoordinate(value, axis)
  if (!result.ok) throw new Error(`Поле «${label}»: ${result.error}`)
  return result.value
}

function site(f: SiteForm, name: string): BudgetSite {
  return {
    latitude_deg: coordinate(f.latitude, 'lat', `Широта (${name})`),
    longitude_deg: coordinate(f.longitude, 'lon', `Долгота (${name})`),
    altitude_m: num(f.altitude_m, `Высота (${name})`),
    frequency_ghz: num(f.frequency_ghz, `Частота (${name})`),
    polarization_tilt_deg: num(f.polarization_tilt_deg, `Поляризация (${name})`),
    antenna_diameter_m: num(f.antenna_diameter_m, `Диаметр антенны (${name})`),
    antenna_efficiency: num(f.antenna_efficiency, `КПД антенны (${name})`),
    antenna_gain_dbi: optional(f.antenna_gain_dbi, `Усиление антенны (${name})`),
    coupling_loss_db: num(f.coupling_loss_db, `Coupling loss (${name})`),
    mispoint_loss_db: num(f.mispoint_loss_db, `Mispoint loss (${name})`),
    other_losses_db: num(f.other_losses_db, `Прочие потери (${name})`),
  }
}

function densitiesOf(f: DensityForm, name: string) {
  return {
    adjacent_channel_dbhz: num(f.adjacent_channel_dbhz, `Csat/ACIo (${name})`),
    adjacent_satellite_dbhz: num(f.adjacent_satellite_dbhz, `Csat/ASIo (${name})`),
    co_channel_dbhz: num(f.co_channel_dbhz, `Csat/CCIo (${name})`),
  }
}

const RATE_LABELS: Record<RateKind, string> = {
  information_rate: 'Информационная скорость',
  symbol_rate: 'Символьная скорость',
  occupied_bandwidth: 'Занимаемая полоса',
}

export const SOLVE_CHOICES: [SolveChoice, string][] = [
  ['none', 'Ничего: рассчитать запас по введённым данным'],
  ['uplink_power', 'Мощность BUC / HPA (минимальную)'],
  ['uplink_antenna_diameter', 'Диаметр антенны uplink (при заданной мощности HPA)'],
  ['downlink_antenna_diameter', 'Диаметр антенны downlink (при заданной мощности uplink)'],
  ['information_rate', 'Максимальную скорость (при заданной мощности uplink)'],
  ['availability', 'Максимальную доступность (при заданной мощности uplink)'],
]

/** Что нужно ввести для выбранной задачи; пустая строка — всё в порядке. */
export function solveProblem(f: BudgetForm): string {
  if (f.solve_for === 'uplink_antenna_diameter' && f.power_mode !== 'hpa_power') {
    return 'Чтобы найти диаметр антенны uplink, задайте мощность HPA (BUC): в блоке «Усилитель и мощность» выберите «Задать мощность HPA».'
  }
  const needsPower = ['downlink_antenna_diameter', 'information_rate', 'availability']
  if (needsPower.includes(f.solve_for) && f.power_mode === 'sized') {
    return 'Для этой задачи мощность uplink должна быть задана: в блоке «Усилитель и мощность» выберите «Задать EIRP» или «Задать мощность HPA».'
  }
  return ''
}

function checkSolveInputs(f: BudgetForm): void {
  const problem = solveProblem(f)
  if (problem) throw new Error(problem)
}

/** Скорость уходит в запрос тем полем, которое выбрал пользователь; при поиске скорости она может быть пустой. */
function rateFields(f: BudgetForm) {
  if (f.solve_for === 'information_rate' && f.rate_value.trim() === '') return {}
  const value = num(f.rate_value, RATE_LABELS[f.rate_kind])
  if (f.rate_kind === 'symbol_rate') return { symbol_rate_msps: value }
  if (f.rate_kind === 'occupied_bandwidth') return { occupied_bandwidth_mhz: value }
  return { information_rate_mbps: value }
}

/** Собирает запрос к /api/v1/budget. Бросает Error с названием поля, если значение не число. */
export function toBudgetRequest(f: BudgetForm): BudgetRequest {
  checkSolveInputs(f)
  const power =
    f.solve_for === 'uplink_power'
      ? {}
      : f.power_mode === 'eirp'
      ? { eirp_dbw: num(f.power_value, 'EIRP несущей') }
      : f.power_mode === 'hpa_power'
        ? { hpa_power_w: num(f.power_value, 'Мощность HPA') }
        : {}
  return {
    uplink: {
      site: site(f.uplink, 'Uplink'),
      interference: densitiesOf(f.uplink_density, 'Uplink'),
      hpa_c_over_imo_dbhz: num(f.hpa_c_over_imo_dbhz, 'HPA C/IMo'),
      hpa_type: f.hpa_type,
      hpa_output_backoff_db: optional(f.hpa_output_backoff_db, 'HPA output back-off'),
      power_control_db: num(f.power_control_db, 'Доступная регулировка мощности'),
      carriers_per_hpa: num(f.carriers_per_hpa, 'Несущих на HPA'),
      ...power,
    },
    downlink: {
      site: site(f.downlink, 'Downlink'),
      interference: densitiesOf(f.downlink_density, 'Downlink'),
      antenna_noise_temperature_k: num(f.antenna_noise_temperature_k, 'Шум антенны'),
      ...(f.lnb_kind === 'noise_figure'
        ? { lnb_noise_figure_db: num(f.lnb_value, 'Шум-фактор LNB') }
        : { lnb_temperature_k: num(f.lnb_value, 'Шумовая температура LNB') }),
      reference_temperature_k: num(f.reference_temperature_k, 'Опорная температура T0'),
      mean_radiating_temperature_k: optional(f.mean_radiating_temperature_k, 'Средняя радиационная температура'),
    },
    satellite: {
      longitude_deg: coordinate(f.satellite_longitude, 'lon', 'Долгота спутника'),
      transponder: {
        type: f.transponder_type,
        sfd_reference_dbw_m2: num(f.sfd_reference_dbw_m2, 'SFD reference'),
        g_over_t_reference_db_k: num(f.g_over_t_reference_db_k, 'G/T reference'),
        g_over_t_uplink_db_k: num(f.g_over_t_uplink_db_k, 'G/T спутника (приём)'),
        attenuator_pad_db: num(f.attenuator_pad_db, 'Attenuator pad'),
        eirp_saturation_dbw: num(f.eirp_saturation_dbw, 'EIRP насыщения'),
        bandwidth_mhz: num(f.bandwidth_mhz, 'Полоса транспондера'),
        ibo_total_db: optional(f.ibo_total_db, 'IBO total'),
        obo_total_db: optional(f.obo_total_db, 'OBO total'),
        c_over_im_db: optional(f.c_over_im_db, 'C/IM транспондера'),
      },
    },
    carrier: {
      modem_id: f.modem_id === '' ? undefined : Number(f.modem_id),
      modulation: f.modulation,
      fec_rate: f.fec_rate,
      ...rateFields(f),
      overhead_pct: num(f.overhead_pct, 'Overhead'),
      spreading_gain_db: num(f.spreading_gain_db, 'Spreading gain'),
      roll_off: num(f.roll_off, 'Roll-off'),
      spacing_factor: num(f.spacing_factor, 'Carrier spacing factor'),
      allocation_step_mhz: num(f.allocation_step_mhz, 'Шаг выделения полосы'),
      implementation_loss_db: num(f.implementation_loss_db, 'Implementation loss'),
      system_margin_db: num(f.system_margin_db, 'System margin'),
    },
    availability: {
      overall_pct: num(f.overall_availability_pct, 'Общая доступность'),
      uplink_pct: optional(f.uplink_availability_pct, 'Доступность uplink'),
    },
    rainfall_map: f.rainfall_map,
    solve_for: f.solve_for === 'none' ? undefined : f.solve_for,
  }
}
