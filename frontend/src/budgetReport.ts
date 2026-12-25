import type { AdjacentLeg, Assumption, BackoffSource, BudgetCase, BudgetResponse, Solution, UplinkCase } from './budgetTypes'
import { toCsv } from './exportCsv'

export type Cell = number | string | null

export interface ReportRow {
  label: string
  values: Cell[]
  unit: string
  /** Подсветка строки: запас считается хорошим, если он не меньше нуля. */
  margin?: boolean
  digits?: number
}

export interface ReportSection {
  title: string
  columns: string[]
  rows: ReportRow[]
}

const CASES = ['Clear', 'Rain Up', 'Rain Dn'] as const

/** Откуда взято значение back-off. */
export const BACKOFF_SOURCE: Record<BackoffSource, string> = {
  input: 'задано',
  curve: 'по характеристике усилителя',
  modcod: 'авто по ModCod',
  balanced: 'баланс мощности и полосы',
  spare_power: 'предел OBO 6 дБ: у транспондера остаётся запас мощности',
  power_limited: 'предел по ModCod: ближе к насыщению нельзя',
  typical: 'типовое по методике',
}

/** Три колонки: Clear / Rain Up / Rain Dn. */
function perCase(response: BudgetResponse, pick: (c: BudgetCase) => Cell): Cell[] {
  return CASES.map((name) => {
    const found = response.cases.find((c) => c.name === name)
    return found ? pick(found) : null
  })
}

const row = (label: string, unit: string, values: Cell[], extra: Partial<ReportRow> = {}): ReportRow => ({
  label,
  unit,
  values,
  ...extra,
})

function uplinkRows(r: BudgetResponse): ReportRow[] {
  const u = (pick: (c: UplinkCase) => Cell) => perCase(r, (c) => pick(c.uplink))
  return [
    row('Transmit EIRP', 'дБВт', u((c) => c.eirp_dbw)),
    row('Uplink power control used', 'дБ', u((c) => c.power_control_used_db)),
    row('Transponder input back-off (total)', 'дБ', u((c) => c.ibo_total_db)),
    row('Input back-off per carrier', 'дБ', u((c) => c.ibo_per_carrier_db)),
    row('Antenna mispoint', 'дБ', u((c) => c.mispoint_db)),
    row('Free space loss', 'дБ', u((c) => c.fspl_db)),
    row('Atmospheric absorption', 'дБ', u((c) => c.attenuation.gaseous_db)),
    row('Tropospheric scintillation', 'дБ', u((c) => c.attenuation.scintillation_db)),
    row('Cloud attenuation', 'дБ', u((c) => c.attenuation.cloud_db)),
    row('Rain attenuation', 'дБ', u((c) => c.attenuation.rain_db)),
    row('Total attenuation (gas-rain-cloud-scintillation)', 'дБ', u((c) => c.attenuation.total_db)),
    row('Other path losses', 'дБ', u((c) => c.other_losses_db)),
    row('C/No (thermal)', 'дБ·Гц', u((c) => c.c_over_no_dbhz)),
    row('C/N (thermal)', 'дБ', u((c) => c.c_over_n_db)),
    row('C/ACI', 'дБ', u((c) => c.interference.adjacent_channel_db)),
    row('C/ASI', 'дБ', u((c) => c.interference.adjacent_satellite_db)),
    row('C/CCI', 'дБ', u((c) => c.interference.co_channel_db)),
    row('C/IM', 'дБ', u((c) => c.interference.intermodulation_db)),
    row('C/XPI (кросс-поляризация)', 'дБ', u((c) => c.interference.cross_polar_db)),
    row('C/(N+I) [ = Es/(No+Io) ]', 'дБ', u((c) => c.c_over_ni_db)),
    row('Eb/(No+Io)', 'дБ', u((c) => c.eb_over_nio_db)),
  ]
}

function downlinkRows(r: BudgetResponse): ReportRow[] {
  const d = (pick: (c: BudgetCase['downlink']) => Cell) => perCase(r, (c) => pick(c.downlink))
  return [
    row('Satellite EIRP total', 'дБВт', d((c) => c.eirp_saturation_dbw)),
    row('Transponder output back-off (total)', 'дБ', d((c) => c.obo_total_db)),
    row('Output back-off per carrier', 'дБ', d((c) => c.obo_per_carrier_db)),
    row('Satellite EIRP per carrier', 'дБВт', d((c) => c.eirp_per_carrier_dbw)),
    row('Antenna mispoint', 'дБ', d((c) => c.mispoint_db)),
    row('Free space loss', 'дБ', d((c) => c.fspl_db)),
    row('Atmospheric absorption', 'дБ', d((c) => c.attenuation.gaseous_db)),
    row('Tropospheric scintillation', 'дБ', d((c) => c.attenuation.scintillation_db)),
    row('Cloud attenuation', 'дБ', d((c) => c.attenuation.cloud_db)),
    row('Rain attenuation', 'дБ', d((c) => c.attenuation.rain_db)),
    row('Total attenuation (gas-rain-cloud-scintillation)', 'дБ', d((c) => c.attenuation.total_db)),
    row('Other path losses', 'дБ', d((c) => c.other_losses_db)),
    row('Noise increase due to precipitation', 'дБ', d((c) => c.noise_increase_db)),
    row('Downlink degradation (DND)', 'дБ', d((c) => c.degradation_db)),
    row('Total system noise', 'К', d((c) => c.system_noise_k)),
    row('Figure of merit (G/T)', 'дБ/К', d((c) => c.g_over_t_db_k)),
    row('C/No (thermal)', 'дБ·Гц', d((c) => c.c_over_no_dbhz)),
    row('C/N (thermal)', 'дБ', d((c) => c.c_over_n_db)),
    row('C/ACI', 'дБ', d((c) => c.interference.adjacent_channel_db)),
    row('C/ASI', 'дБ', d((c) => c.interference.adjacent_satellite_db)),
    row('C/CCI', 'дБ', d((c) => c.interference.co_channel_db)),
    row('C/IM', 'дБ', d((c) => c.interference.intermodulation_db)),
    row('C/XPI (кросс-поляризация)', 'дБ', d((c) => c.interference.cross_polar_db)),
    row('C/(N+I) [ = Es/(No+Io) ]', 'дБ', d((c) => c.c_over_ni_db)),
    row('Eb/(No+Io)', 'дБ', d((c) => c.eb_over_nio_db)),
  ]
}

function totalRows(r: BudgetResponse): ReportRow[] {
  const t = (pick: (c: BudgetCase['end_to_end']) => Cell) => perCase(r, (c) => pick(c.end_to_end))
  return [
    row('C/No (thermal)', 'дБ·Гц', t((c) => c.c_over_no_dbhz)),
    row('C/N (thermal)', 'дБ', t((c) => c.c_over_n_db)),
    row('C/ACI', 'дБ', t((c) => c.interference.adjacent_channel_db)),
    row('C/ASI', 'дБ', t((c) => c.interference.adjacent_satellite_db)),
    row('C/CCI', 'дБ', t((c) => c.interference.co_channel_db)),
    row('C/IM', 'дБ', t((c) => c.interference.intermodulation_db)),
    row('C/XPI (кросс-поляризация)', 'дБ', t((c) => c.interference.cross_polar_db)),
    row('C/I (total)', 'дБ', t((c) => c.c_over_i_db)),
    row('C/(No+Io)', 'дБ·Гц', t((c) => c.c_over_n0io_dbhz)),
    row('C/(N+I) [ = Es/(No+Io) ]', 'дБ', t((c) => c.c_over_ni_db)),
    row('Eb/(No+Io)', 'дБ', t((c) => c.eb_over_nio_db)),
    row('Implementation loss', 'дБ', t((c) => c.implementation_loss_db)),
    row('System margin', 'дБ', t((c) => c.system_margin_db)),
    row('Net Es/(No+Io)', 'дБ', t((c) => c.net_es_over_nio_db)),
    row('Required Es/(No+Io)', 'дБ', t((c) => c.required_es_over_nio_db)),
    row('Excess margin', 'дБ', t((c) => c.excess_margin_db), { margin: true }),
  ]
}

/** Все таблицы отчёта в порядке SatMaster Pro. */
/** Затухание на uplink в дождь сверх ясного неба: то, что может компенсировать регулировка мощности (UPC). */
export function upcFadeDb(r: BudgetResponse): number | null {
  const clear = r.cases.find((c) => c.name === 'Clear')
  const rain = r.cases.find((c) => c.name === 'Rain Up')
  if (!clear || !rain) return null
  return rain.uplink.attenuation.total_db - clear.uplink.attenuation.total_db
}

function neighbourSections(r: BudgetResponse): ReportSection[] {
  if (r.adjacent_satellites.length === 0) return []
  const slot = (lon: number) => `${Number(Math.abs(lon).toFixed(2))}°${lon >= 0 ? 'E' : 'W'}`
  return [
    {
      title: 'Соседние спутники (интерференция по диаграммам направленности)',
      columns: ['Uplink', 'Downlink'],
      rows: r.adjacent_satellites.flatMap((n) => {
        const who = `${n.name} (${slot(n.longitude_deg)}${n.orthogonal_polarization ? ', ортогональная поляризация' : ''})`
        const both = (pick: (leg: AdjacentLeg) => Cell) => [pick(n.uplink), pick(n.downlink)]
        return [
          row(`${who}: угол между спутниками со станции`, '°', both((l) => l.separation_deg), { digits: 3 }),
          row(`${who}: подавление антенной (${n.pattern})`, 'дБ', both((l) => l.discrimination_db)),
          row(`${who}: доля спектра в полосе несущей`, '%', both((l) => l.overlap_pct), { digits: 1 }),
          row(`${who}: Csat/ASIo`, 'дБ·Гц', both((l) => l.csat_over_asio_dbhz)),
        ]
      }),
    },
  ]
}

export function buildReport(r: BudgetResponse): ReportSection[] {
  const sat = r.saturation
  const up = r.uplink_general
  const down = r.downlink_general
  const both = (pick: (g: BudgetResponse['uplink_general']) => Cell) => [pick(up), pick(down)]
  const sp = r.station_power
  const ss = r.space_segment
  const d = r.derived

  return [
    {
      title: 'Вычисленные исходные данные',
      columns: ['Значение'],
      rows: [
        ...(d.band ? [row('Диапазон расчёта (по нему типовые значения)', '', [d.band])] : []),
        row('Effective SFD', 'дБВт/м²', [d.effective_sfd_dbw_m2]),
        row(`Транспондер: input back-off total (${BACKOFF_SOURCE[d.transponder_backoff_source]})`, 'дБ', [d.transponder_ibo_db]),
        row(`Транспондер: output back-off total (${BACKOFF_SOURCE[d.transponder_backoff_source]})`, 'дБ', [d.transponder_obo_db]),
        row(`HPA станции: input back-off (${BACKOFF_SOURCE[d.hpa_backoff_source]})`, 'дБ', [d.hpa_ibo_db]),
        row(`HPA станции: output back-off (${BACKOFF_SOURCE[d.hpa_backoff_source]})`, 'дБ', [d.hpa_obo_db]),
        row('Спектральная эффективность ModCod', 'бит/симв', [d.spectral_efficiency], { digits: 6 }),
        row('FEC code rate (эффективный)', '', [d.fec_rate_effective], { digits: 4 }),
        row('Required Es/No', 'дБ', [d.required_es_n0_db]),
        row('Required Eb/No', 'дБ', [d.required_eb_n0_db]),
        row('Availability uplink', '%', [d.uplink_availability_pct], { digits: 4 }),
        row('Availability downlink', '%', [d.downlink_availability_pct], { digits: 4 }),
      ],
    },
    ...neighbourSections(r),
    {
      title: 'Calculations at Saturation',
      columns: ['Значение'],
      rows: [
        row('Gain 1 m²', 'дБ/м²', [sat.gain_1m2_db]),
        row('Uplink C/No', 'дБ·Гц', [sat.uplink_c_over_no_dbhz]),
        row('Downlink C/No', 'дБ·Гц', [sat.downlink_c_over_no_dbhz]),
        row('Total C/No', 'дБ·Гц', [sat.total_c_over_no_dbhz]),
        row('Uplink EIRP for saturation', 'дБВт', [sat.uplink_eirp_for_saturation_dbw]),
      ],
    },
    {
      title: 'General Calculations',
      columns: ['Up', 'Down'],
      rows: [
        row('Elevation', '°', both((g) => g.elevation_deg)),
        row('True azimuth', '°', both((g) => g.azimuth_deg)),
        row('Path distance to satellite', 'км', both((g) => g.distance_km)),
        row('Propagation time delay', 'с', both((g) => g.delay_s), { digits: 6 }),
        row('XPD during rain (ITU-R P.618)', 'дБ', both((g) => g.xpd_rain_db)),
        row('Antenna efficiency', '%', both((g) => g.antenna_efficiency_pct)),
        row('Antenna gain', 'дБи', both((g) => g.antenna_gain_dbi)),
        row('Availability (average year)', '%', both((g) => g.availability_pct), { digits: 4 }),
        row('Link downtime (average year)', 'ч', both((g) => g.downtime_hours), { digits: 3 }),
        row('Availability (worst month)', '%', both((g) => g.worst_month_availability_pct), { digits: 4 }),
        row('Link downtime (worst month)', 'ч', both((g) => g.worst_month_downtime_hours), { digits: 3 }),
      ],
    },
    { title: 'Uplink Calculation', columns: [...CASES], rows: uplinkRows(r) },
    { title: 'Downlink Calculation', columns: [...CASES], rows: downlinkRows(r) },
    { title: 'Totals per Carrier (End-to-End)', columns: [...CASES], rows: totalRows(r) },
    {
      title: 'EIRP Density Calculations',
      columns: [...CASES],
      rows: [
        row('Flange transmit (up)', 'дБВт/Гц', perCase(r, (c) => c.eirp_density.flange_transmit_dbw_hz)),
        row('Satellite (down)', 'дБВт/Гц', perCase(r, (c) => c.eirp_density.satellite_dbw_hz)),
        row('Flange receive (down)', 'дБВт/Гц', perCase(r, (c) => c.eirp_density.flange_receive_dbw_hz)),
      ],
    },
    {
      title: 'Earth Station Power Requirements',
      columns: ['Значение'],
      rows: [
        row('EIRP per carrier', 'дБВт', [sp.eirp_per_carrier_dbw]),
        row('Available uplink power control', 'дБ', [sp.power_control_db]),
        row('Uplink fade to compensate by power control (Rain Up − Clear)', 'дБ', [upcFadeDb(r)]),
        row('Total EIRP required', 'дБВт', [sp.total_eirp_dbw]),
        row('Antenna gain', 'дБи', [sp.antenna_gain_dbi]),
        row('Antenna feed flange power per carrier', 'дБВт', [sp.flange_power_dbw]),
        row('HPA output back-off', 'дБ', [sp.hpa_output_backoff_db]),
        row('Waveguide loss', 'дБ', [sp.waveguide_loss_db]),
        row('Number of HPA carriers', '', [sp.carriers_per_hpa], { digits: 0 }),
        row('Total HPA power required', 'дБВт', [sp.hpa_power_dbw], { digits: 4 }),
        row('Required HPA power', 'Вт', [sp.hpa_power_w], { digits: 4 }),
      ],
    },
    {
      title: 'Space Segment Utilization',
      columns: ['Значение'],
      rows: [
        row('Overall availability', '%', [ss.overall_availability_pct], { digits: 4 }),
        row('Information rate', 'Мбит/с', [ss.information_rate_mbps], { digits: 4 }),
        row('Information rate (inc overhead)', 'Мбит/с', [ss.information_rate_with_overhead_mbps], { digits: 4 }),
        row('Transmit rate', 'Мбит/с', [ss.transmit_rate_mbps], { digits: 4 }),
        row('Symbol rate', 'Мбод', [ss.symbol_rate_msps], { digits: 4 }),
        row('Noise Bandwidth', 'дБ·Гц', [ss.noise_bandwidth_dbhz]),
        row('Occupied bandwidth', 'МГц', [ss.occupied_bandwidth_mhz], { digits: 4 }),
        row('Minimum allocated bandwidth required', 'МГц', [ss.minimum_allocated_bandwidth_mhz], { digits: 4 }),
        row('Allocated transponder bandwidth', 'МГц', [ss.allocated_bandwidth_mhz], { digits: 4 }),
        row('Link efficiency', 'бит/с/Гц', [ss.link_efficiency_bps_hz], { digits: 3 }),
        row('Percentage transponder bandwidth used', '%', [ss.bandwidth_used_pct]),
        row('Used transponder power', 'дБВт', [ss.used_power_dbw]),
        row('Percentage transponder power used', '%', [ss.power_used_pct]),
        row('Max carriers / transponder', '', [ss.max_carriers]),
        row('Limited by', '', [ss.limited_by]),
        row('Power equivalent bandwidth usage', 'МГц', [ss.power_equivalent_bandwidth_mhz], { digits: 4 }),
      ],
    },
  ]
}

const formatCell = (value: Cell, digits: number): string =>
  value === null ? '—' : typeof value === 'number' ? value.toLocaleString('ru-RU', { minimumFractionDigits: digits, maximumFractionDigits: digits }) : value

export const formatReportCell = (row: ReportRow, value: Cell): string => formatCell(value, row.digits ?? 2)

const CSV_VALUE_COLUMNS = 3
const padValues = (values: Cell[]): Cell[] => [...values, ...Array<Cell>(CSV_VALUE_COLUMNS - values.length).fill('')]

/** Весь отчёт одним CSV (для Excel): раздел, параметр, до трёх значений, единица. */
export function budgetToCsv(r: BudgetResponse): string {
  const rows: Cell[][] = []
  for (const section of buildReport(r)) {
    rows.push([section.title, '', ...padValues([]), ''])
    rows.push(['', 'Параметр', ...padValues(section.columns), 'Единица'])
    for (const line of section.rows) rows.push(['', line.label, ...padValues(line.values), line.unit])
  }
  return toCsv(['Раздел', 'Параметр', 'Значение 1', 'Значение 2', 'Значение 3', 'Единица'], rows)
}


export interface SolutionText {
  title: string
  detail: string
  ok: boolean
}

const number = (value: number, digits = 2) => value.toLocaleString('ru-RU', { maximumFractionDigits: digits })

const SOLUTION_TITLES: Record<Solution['target'], string> = {
  uplink_power: 'Минимальная мощность BUC / HPA',
  uplink_antenna_diameter: 'Минимальный диаметр антенны uplink',
  downlink_antenna_diameter: 'Минимальный диаметр антенны downlink',
  information_rate: 'Максимальная информационная скорость',
  availability: 'Максимальная общая доступность',
}

/** Текст результата подбора по-русски: что найдено и чем ограничено. */
export function describeSolution(solution: Solution, response: BudgetResponse): SolutionText {
  const value = `${number(solution.value, solution.unit === '%' ? 4 : 3)} ${solution.unit}`
  const title = SOLUTION_TITLES[solution.target]
  const margin = number(solution.margin_db, 2)
  // Диаметр растёт навстречу запасу, скорость и доступность — против: поэтому «лучший» край диапазона разный
  const decreasing = solution.target === 'information_rate' || solution.target === 'availability'
  const reachedUpperEnd = decreasing ? solution.status === 'at_limit' : solution.status === 'not_reachable'
  const bound = reachedUpperEnd ? solution.range_high : solution.range_low
  const boundText = bound === null ? '' : `${number(bound, solution.unit === '%' ? 2 : 3)} ${solution.unit}`
  const extra = {
    uplink_power: `EIRP несущей ${number(response.station_power.eirp_per_carrier_dbw)} дБВт`,
    uplink_antenna_diameter: `мощность HPA ${number(response.station_power.hpa_power_w)} Вт`,
    downlink_antenna_diameter: `EIRP несущей ${number(response.station_power.eirp_per_carrier_dbw)} дБВт`,
    information_rate: `символьная скорость ${number(response.space_segment.symbol_rate_msps, 3)} Мбод, полоса ${number(response.space_segment.occupied_bandwidth_mhz, 3)} МГц`,
    availability: `uplink ${number(response.derived.uplink_availability_pct, 4)} %, downlink ${number(response.derived.downlink_availability_pct, 4)} %`,
  }[solution.target]

  if (solution.status === 'solved') {
    return { title, ok: true, detail: `${value} (${extra}). Запас при этом значении: ${margin} дБ.` }
  }
  if (solution.status === 'at_limit') {
    const reason = {
      uplink_power: '',
      uplink_antenna_diameter: `Хватает даже самой маленькой антенны из диапазона поиска (${boundText}).`,
      downlink_antenna_diameter: `Хватает даже самой маленькой антенны из диапазона поиска (${boundText}).`,
      information_rate: 'Скорость ограничена транспондером: несущая занимает всю его полосу, а мощности ещё хватает.',
      availability: `Достигнут верхний предел модели ITU-R (${boundText}), мощности хватает.`,
    }[solution.target]
    return { title, ok: true, detail: `${value} (${extra}). ${reason}` }
  }
  const reason = {
    uplink_power: '',
    uplink_antenna_diameter: `Даже антенна ${boundText} не даёт нужного запаса при этом BUC.`,
    downlink_antenna_diameter: `Даже антенна ${boundText} не даёт нужного запаса при такой мощности uplink.`,
    information_rate: `Даже минимальная скорость ${boundText} не проходит по запасу.`,
    availability: `Даже при доступности ${boundText} запас отрицателен.`,
  }[solution.target]
  return {
    title,
    ok: false,
    detail: `Не достижимо. ${reason} Запас в лучшем случае ${margin} дБ: увеличьте мощность, антенны или ослабьте требования.`,
  }
}


const NEIGHBOUR_LABELS: Record<string, string> = {
  power_offset_db: 'превышение мощности над нашей несущей',
  bandwidth_mhz: 'полоса (как у нашего транспондера)',
}

function assumptionValue(a: Assumption): string {
  if (a.source === 'not_accounted' || a.value === null) return '—'
  return typeof a.value === 'number' ? `${number(a.value, 2)}${a.unit ? ` ${a.unit}` : ''}` : a.value
}

/** Русские названия автоматически выбранных данных (по ключу вида «uplink.coupling_loss_db»). */
const ASSUMPTION_LABELS: Record<string, string> = {
  altitude_m: 'Высота над уровнем моря',
  polarization_tilt_deg: 'Поляризация (наклон на станции по ITU-R P.838, с учётом скоса)',
  antenna_efficiency: 'КПД антенны',
  coupling_loss_db: 'Coupling loss',
  mispoint_loss_db: 'Antenna mispoint loss',
  hpa_type: 'Тип усилителя HPA',
  station_type: 'Тип станции',
  hpa_output_backoff_db: 'HPA output back-off',
  hpa_c_over_imo_dbhz: 'HPA C/IMo (интермодуляция усилителя)',
  interference: 'Помехи (Csat/ACIo, Csat/ASIo, Csat/CCIo)',
  'interference.adjacent_channel': 'Помеха от соседнего канала (Csat/ACIo)',
  'interference.adjacent_satellite': 'Помеха от соседнего спутника (Csat/ASIo)',
  'interference.co_channel': 'Помеха от совмещённого канала (Csat/CCIo)',
  antenna_noise_temperature_k: 'Шумовая температура антенны (ясное небо)',
  lnb_noise_figure_db: 'Шум-фактор LNB',
  lnb_temperature_k: 'Шумовая температура LNB',
  type: 'Усилитель транспондера',
  carriers: 'Несущих в транспондере (по занятой полосе)',
  operating_point: 'Рабочая точка транспондера',
  load_plan: 'План загрузки транспондера',
  eirp_dbw: 'EIRP несущей (по плану загрузки)',
  ibo_total_db: 'Input back-off total',
  obo_total_db: 'Output back-off total',
  station_xpd_db: 'XPD антенны станции (повторное использование частот)',
  satellite_xpd_db: 'XPD антенны спутника (повторное использование частот)',
  c_over_im_db: 'C/IM транспондера (интермодуляция)',
  roll_off: 'Roll-off',
  spacing_factor: 'Carrier spacing factor',
  allocation_step_mhz: 'Шаг выделения полосы',
  implementation_loss_db: 'Implementation loss',
  system_margin_db: 'System margin',
}

const LEG_LABELS: Record<string, string> = { uplink: 'Uplink', downlink: 'Downlink', transponder: 'Транспондер', carrier: 'Несущая', frequency_reuse: 'Повторное использование частот' }

export const SOURCE_TEXT: Record<Assumption['source'], string> = {
  typical: 'типовое значение',
  itu_map: 'карта ITU-R',
  computed: 'рассчитано',
  not_accounted: 'не учитывается',
}

/** Строка раздела «Принято автоматически»: название, что принято и почему. */
export function describeAssumption(a: Assumption): { label: string; value: string; source: string } {
  const value = assumptionValue(a)
  const neighbour = /^adjacent_satellites\[(\d+)\]\.(.+)$/.exec(a.key)
  if (neighbour) {
    return { label: `Сосед ${Number(neighbour[1]) + 1}: ${NEIGHBOUR_LABELS[neighbour[2]] ?? neighbour[2]}`, value, source: SOURCE_TEXT[a.source] }
  }
  if (a.key === 'band') {
    return { label: 'Диапазон (по частоте)', value, source: SOURCE_TEXT[a.source] }
  }
  if (a.key === 'antenna_pattern') {
    return { label: 'Диаграмма направленности антенн станций (соседние спутники)', value, source: SOURCE_TEXT[a.source] }
  }
  const [leg, ...rest] = a.key.split('.')
  const name = ASSUMPTION_LABELS[rest.join('.')] ?? rest.join('.')
  return { label: `${LEG_LABELS[leg] ?? leg}: ${name}`, value, source: SOURCE_TEXT[a.source] }
}

const ru = (value: number, digits: number) =>
  value.toLocaleString('ru-RU', { minimumFractionDigits: digits, maximumFractionDigits: digits })

/**
 * Почему несущая не помещается в транспондер (пустой список — помещается).
 * Полоса транспондера в ответе отдельно не приходит, поэтому она восстанавливается из выделенной полосы несущей.
 */
/** Подбор не нашёл мощности uplink, при которой достигается требуемый Es/No (помехи, интермодуляция или downlink не пускают): показан лучший результат. */
export function isUnreachable(response: BudgetResponse): boolean {
  return !response.link_works && (response.validity ?? []).some((note) => note.code === 'link.unreachable')
}

/** Подбор мощности упёрся в потолок транспондера: несущая занимает 100 % его мощности, а запас всё равно отрицателен. */
export function isCappedByTransponder(response: BudgetResponse): boolean {
  return response.mode === 'sized' && !response.link_works && response.space_segment.power_used_pct >= 99.99
}

export function transponderFitProblems(response: BudgetResponse): string[] {
  const ss = response.space_segment
  if (ss.fits_transponder && isCappedByTransponder(response) && !isUnreachable(response)) {
    return [
      `Подбор мощности остановился там, где несущая занимает 100 % мощности транспондера (больше он дать не может), ` +
        `но запас всё равно отрицателен. Увеличьте приёмную антенну, выберите менее требовательный ModCod, уменьшите скорость или снизьте доступность.`,
    ]
  }
  if (ss.fits_transponder) return []
  const transponderMhz = ss.bandwidth_used_pct > 0 ? (ss.allocated_bandwidth_mhz * 100) / ss.bandwidth_used_pct : 0
  const problems: string[] = []
  if (ss.bandwidth_used_pct > 100) {
    problems.push(
      `Полоса несущей ${ru(ss.allocated_bandwidth_mhz, 2)} МГц — ${ru(ss.bandwidth_used_pct, 1)} % транспондера ` +
        `(${ru(transponderMhz, 1)} МГц): несущая не помещается в транспондер. Уменьшите скорость или выберите более плотный ModCod.`,
    )
  }
  if (ss.power_used_pct > 100) {
    const remedy =
      response.mode === 'sized'
        ? 'Увеличьте приёмную антенну, выберите менее требовательный ModCod или уменьшите скорость.'
        : 'Уменьшите EIRP uplink (мощность HPA): несущая перегружает транспондер.'
    problems.push(
      `Несущей нужно ${ru(ss.power_used_pct, 1)} % мощности транспондера: PEB ${ru(ss.power_equivalent_bandwidth_mhz, 2)} МГц ` +
        `больше полосы транспондера ${ru(transponderMhz, 1)} МГц — энергетики транспондера не хватает. ${remedy}`,
    )
  }
  return problems
}
