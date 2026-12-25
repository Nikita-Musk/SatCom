import { formatCoordinate, parseCoordinate, type Axis } from './coordinates'
import type { AntennaPattern, BudgetRequest, NeighbourCandidate, BudgetSite, InterferenceDensities, SatelliteProfileData, SolveFor } from './budgetTypes'
import { mergeDefaults } from './persist'

export type PowerMode = 'sized' | 'eirp' | 'hpa_power'
export type RateKind = 'information_rate' | 'symbol_rate' | 'occupied_bandwidth'
export type SolveChoice = 'none' | SolveFor

/**
 * Поля формы бюджета. Все значения — строки, чтобы можно было печатать «1.» и «-».
 *
 * Обязательные поля (помечены «*» в интерфейсе) заполнены примером. Пустая строка в остальных полях
 * означает AUTO: программа сама выберет значение (типовое, по карте ITU-R или расчётом) и покажет выбор в отчёте.
 */
export interface SiteForm {
  latitude: string // обязательно, с буквой полушария: 5.0N
  longitude: string // обязательно: 35.0E
  altitude_m: string // AUTO: карта ITU-R P.1511
  frequency_ghz: string // обязательно
  polarization: string // horizontal, vertical, circular; AUTO: круговая
  polarization_tilt_deg: string // наклон на станции (по ITU-R P.838), заменяет polarization; в форме не вводится
  antenna_diameter_m: string // обязательно
  station_type: string // VSAT, HUB или DEFAULT: типовой coupling loss 0.3 / 1.0 / 0.5 дБ
  antenna_efficiency: string // AUTO: 0.65
  antenna_gain_dbi: string // AUTO: по диаметру и КПД
  coupling_loss_db: string // AUTO: по диапазону и направлению
  pointing_error_deg: string // AUTO: 20 % ширины луча, не более 0.4°
  mispoint_loss_db: string // AUTO: по ошибке наведения
  other_losses_db: string // AUTO: 0
}

export interface DensityForm {
  none: boolean // не учитывать типовые помехи
  adjacent_channel_dbhz: string // AUTO: не учитывается
  adjacent_satellite_dbhz: string
  co_channel_dbhz: string
}

/** Соседний спутник; обязательна только долгота, остальное — AUTO. */
export interface NeighbourForm {
  longitude: string // обязательно, с буквой полушария
  name: string // AUTO: позиция
  power_offset_db: string // AUTO: 0 (сеть того же класса)
  bandwidth_mhz: string // AUTO: как у транспондера
  center_offset_mhz: string // AUTO: 0
  orthogonal: boolean // противоположная поляризация
}

export const emptyNeighbour = (): NeighbourForm => ({
  longitude: '',
  name: '',
  power_offset_db: '',
  bandwidth_mhz: '',
  center_offset_mhz: '',
  orthogonal: false,
})

/** Сосед формы из спутника каталога: долгота и название, остальное — AUTO (сеть того же класса). */
export const neighbourFromCandidate = (c: NeighbourCandidate): NeighbourForm => ({
  ...emptyNeighbour(),
  longitude: formatCoordinate(c.longitude_deg, 'lon'),
  name: c.name,
})

export const ANTENNA_PATTERNS: AntennaPattern[] = ['ITU-R S.580-6', 'ITU-R S.465-6']

export interface BudgetForm {
  uplink: SiteForm
  uplink_density: DensityForm
  hpa_c_over_imo_dbhz: string // AUTO: не учитывается
  hpa_type: string // AUTO: SSPA
  hpa_output_backoff_db: string // AUTO: по ModCod
  power_control_db: string // AUTO: 0
  carriers_per_hpa: string // AUTO: 1
  power_mode: PowerMode // sized — AUTO: подобрать минимальную
  power_value: string // EIRP, дБВт или мощность HPA, Вт — по режиму

  downlink: SiteForm
  downlink_density: DensityForm
  antenna_noise_temperature_k: string // AUTO: расчёт по газам ITU-R + 30 К
  lnb_kind: 'noise_figure' | 'temperature'
  lnb_value: string // AUTO: шум-фактор 1.0 дБ
  reference_temperature_k: string // AUTO: 290
  mean_radiating_temperature_k: string // AUTO: карта P.1510

  satellite_id: string // выбран из каталога (не входит в запрос); нужен для сохранения параметров
  satellite_name: string
  satellite_longitude: string // обязательно
  transponder_type: string // AUTO: TWTA
  sfd_reference_dbw_m2: string // обязательно
  g_over_t_reference_db_k: string // AUTO: 0
  g_over_t_uplink_db_k: string // обязательно
  attenuator_pad_db: string // AUTO: 0
  eirp_saturation_dbw: string // обязательно
  bandwidth_mhz: string // обязательно
  ibo_total_db: string // AUTO
  obo_total_db: string // AUTO
  c_over_im_db: string // AUTO: нет интермодуляции (одна несущая) или по рабочей точке (несколько)
  carriers: string // AUTO: 1
  balanced: boolean // false (AUTO): фиксированная точка методики, как у SatMaster; true: точка транспондера подбирается по линии (PEB = BW)
  typical_neighbours: boolean // false (AUTO): Csat/ASIo 100 дБ·Гц, как у SatMaster; true: два типовых соседа ±2° по диаграмме антенны
  c_over_im_falls_with_fade: boolean // false (AUTO, как у SatMaster): C/IM постоянен в дожде на uplink; true: падает вместе с замиранием несущей
  c_over_im_for_lone_carrier: boolean // true (AUTO, как у SatMaster): и у одной несущей C/IM по закону усилителя; false: у одной несущей C/IM нет

  modem_id: string // AUTO: стандарт ниже
  standard: string // обязательно: DVB-S2 или DVB-S2X
  modulation: string // обязательно
  fec_rate: string // обязательно
  rate_kind: RateKind
  rate_value: string // обязательно (кроме поиска скорости)
  overhead_pct: string // AUTO: 0
  spreading_gain_db: string // AUTO: 0
  roll_off: string // AUTO: 0.2
  spacing_factor: string // AUTO: 1.3
  allocation_step_mhz: string // AUTO: 0.01
  implementation_loss_db: string // AUTO: 0
  threshold_mode: ThresholdMode // откуда требуемый порог Es/N0: из ModCod или вручную
  threshold_value: string // введённое вручную число (Es/N0 или Eb/N0, по threshold_mode)
  system_margin_db: string // AUTO: 0
  pilots: boolean // false (AUTO, таблица ETSI): без пилотов; true: пилоты DVB-S2 снижают спектральную эффективность

  overall_availability_pct: string // число — жёсткое требование (ровно столько); пусто — AUTO: максимальная при заданной мощности
  uplink_availability_pct: string // AUTO: подбирается
  downlink_availability_pct: string // AUTO: по общей; вместе с uplink — общая равна их произведению (как в SatMaster)
  rainfall_map: string

  neighbours: NeighbourForm[]
  antenna_pattern: string // AUTO: ITU-R S.580-6
  reuse: boolean // повторное использование частот на другой поляризации
  station_xpd_db: string // AUTO: 30
  satellite_xpd_db: string // AUTO: 30

  solve_for: SolveChoice
}

/** Версии карты интенсивности дождя R0.01 (значение уходит в API как есть, подпись объясняет различие). */
export const RAINFALL_CHOICES: [string, string][] = [
  ['ITU-R P.837-7', 'P.837-7 (2017) — последняя версия, которую поддерживает расчёт (в ITU-R с 09/2025 есть P.837-8)'],
  ['ITU-R P.837-6', 'P.837-6 (2012) — прежняя карта, по ней считает SatMaster Pro'],
]
export const RAINFALL_MAPS = RAINFALL_CHOICES.map(([value]) => value)
export const STANDARDS = ['DVB-S2', 'DVB-S2X']
export const STATION_TYPE_CHOICES: [string, string][] = [
  ['VSAT', 'VSAT (coupling loss 0.3 дБ)'],
  ['HUB', 'HUB (coupling loss 1 дБ)'],
  ['DEFAULT', 'Стандартная (coupling loss 0.5 дБ)'],
]

/** Откуда берётся требуемый порог демодулятора: из ModCod (стандарт или модем) или вводится вручную как Es/N0 либо Eb/N0. */
export type ThresholdMode = 'modcod' | 'es_n0' | 'eb_n0'
export const THRESHOLD_CHOICES: [ThresholdMode, string][] = [
  ['modcod', 'По ModCod (стандарт или модем)'],
  ['es_n0', 'Вручную: Es/N0'],
  ['eb_n0', 'Вручную: Eb/N0'],
]

/** Eb/N0 = Es/N0 − 10·lg η, где η — спектральная эффективность ModCod (ETSI EN 302 307-1, Table 13, примечание). */
export const esToEb = (es: number, efficiency: number) => es - 10 * Math.log10(efficiency)
export const ebToEs = (eb: number, efficiency: number) => eb + 10 * Math.log10(efficiency)

const round2 = (value: number) => String(Math.round(value * 100) / 100)

/**
 * Смена способа задания порога: введённое число пересчитывается (Es/N0 ↔ Eb/N0), из ModCod подставляется его значение,
 * чтобы поле не было пустым.
 */
export function withThresholdMode(
  form: BudgetForm,
  mode: ThresholdMode,
  modcod: { ideal_es_n0_db: number; spectral_efficiency: number } | undefined,
): Partial<BudgetForm> {
  if (mode === 'modcod') return { threshold_mode: mode, threshold_value: '' }
  const typed = Number(form.threshold_value.replace(',', '.'))
  const hasTyped = form.threshold_mode !== 'modcod' && form.threshold_value.trim() !== '' && Number.isFinite(typed)
  if (!modcod) return { threshold_mode: mode, threshold_value: hasTyped ? form.threshold_value : '' }
  let es = modcod.ideal_es_n0_db
  if (hasTyped) es = form.threshold_mode === 'es_n0' ? typed : ebToEs(typed, modcod.spectral_efficiency)
  return { threshold_mode: mode, threshold_value: round2(mode === 'es_n0' ? es : esToEb(es, modcod.spectral_efficiency)) }
}
/**
 * Roll-off: 0.35 / 0.25 / 0.20 — DVB-S2, 0.15 / 0.10 / 0.05 добавляет DVB-S2X; многие модемы (Comtech, Newtec) дают их и в режиме DVB-S2,
 * поэтому выбор один для обоих стандартов (владелец, 2026-10-16: «добавить выбор roll-off 5, 10, 15 %»).
 */
const ALL_ROLL_OFFS = ['0.05', '0.10', '0.15', '0.20', '0.25', '0.35']
export const ROLL_OFFS: Record<string, string[]> = {
  'DVB-S2': ALL_ROLL_OFFS,
  'DVB-S2X': ALL_ROLL_OFFS,
}

/** Диапазоны спутниковой связи, ГГц (как на сервере: `_BANDS` в station_losses.py). */
const BANDS: [number, number, string][] = [
  [3.4, 7.1, 'C'],
  [7.1, 8.5, 'X'],
  [10.7, 14.8, 'Ku'],
  [17.3, 31.0, 'Ka'],
]

/** Диапазон, которому принадлежит частота; пусто — частота не введена или вне диапазонов связи. Выбирается автоматически, так же как на сервере. */
export function bandOfFrequency(frequency: string): string {
  const value = Number(frequency.replace(',', '.'))
  if (frequency.trim() === '' || !Number.isFinite(value)) return ''
  return BANDS.find(([low, high]) => value >= low && value <= high)?.[2] ?? ''
}

/** Подсказка под полем частоты: какой диапазон определён и что от него зависит. */
export function bandHint(frequency: string): string {
  const band = bandOfFrequency(frequency)
  if (band === 'C' || band === 'Ku')
    return `Диапазон ${band} (по частоте)`
  if (band !== '') return `Диапазон ${band}: типовые значения приближённые (таблицы есть только для C и Ku)`
  if (frequency.trim() === '') return ''
  return 'Между диапазонами связи: типовые значения приближённые'
}

export const AMPLIFIER_TYPES = ['TWTA', 'SSPA']
/** Усилитель транспондера: LTWTA — TWTA с линеаризатором (LCAMP + TWTA). */
export const TRANSPONDER_TYPES = ['TWTA', 'LTWTA', 'SSPA']

const emptySite = (over: Partial<SiteForm>): SiteForm => ({
  latitude: '',
  longitude: '',
  altitude_m: '',
  frequency_ghz: '',
  polarization: '',
  polarization_tilt_deg: '',
  antenna_diameter_m: '',
  station_type: 'VSAT',
  antenna_efficiency: '',
  antenna_gain_dbi: '',
  coupling_loss_db: '',
  pointing_error_deg: '',
  mispoint_loss_db: '',
  other_losses_db: '',
  ...over,
})

const noDensities = (): DensityForm => ({ none: false, adjacent_channel_dbhz: '', adjacent_satellite_dbhz: '', co_channel_dbhz: '' })

/** Синтетический пример (не данные какого-либо реального спутника): заполнены только обязательные поля. */
export const defaultBudgetForm: BudgetForm = {
  uplink: emptySite({ latitude: '5.0N', longitude: '35.0E', frequency_ghz: '14.2', antenna_diameter_m: '3.7' }),
  uplink_density: noDensities(),
  hpa_c_over_imo_dbhz: '',
  hpa_type: '',
  hpa_output_backoff_db: '',
  power_control_db: '',
  carriers_per_hpa: '',
  power_mode: 'sized',
  power_value: '',

  downlink: emptySite({ latitude: '6.0N', longitude: '37.0E', frequency_ghz: '11.5', antenna_diameter_m: '2.4' }),
  downlink_density: noDensities(),
  antenna_noise_temperature_k: '',
  lnb_kind: 'noise_figure',
  lnb_value: '',
  reference_temperature_k: '',
  mean_radiating_temperature_k: '',

  satellite_id: '',
  satellite_name: '',
  satellite_longitude: '42.0E',
  transponder_type: '',
  sfd_reference_dbw_m2: '-85',
  g_over_t_reference_db_k: '',
  g_over_t_uplink_db_k: '2.5',
  attenuator_pad_db: '',
  eirp_saturation_dbw: '49',
  bandwidth_mhz: '36',
  ibo_total_db: '',
  obo_total_db: '',
  c_over_im_db: '',
  carriers: '',
  balanced: false,
  typical_neighbours: false,
  c_over_im_falls_with_fade: false,
  c_over_im_for_lone_carrier: true,

  modem_id: '',
  standard: 'DVB-S2',
  modulation: 'QPSK',
  fec_rate: '3/4',
  rate_kind: 'information_rate',
  rate_value: '10',
  overhead_pct: '',
  spreading_gain_db: '',
  roll_off: '',
  spacing_factor: '',
  allocation_step_mhz: '',
  implementation_loss_db: '',
  threshold_mode: 'modcod',
  threshold_value: '',
  system_margin_db: '',
  pilots: false,

  overall_availability_pct: '99.5',
  uplink_availability_pct: '',
  downlink_availability_pct: '',
  rainfall_map: 'ITU-R P.837-6',

  neighbours: [],
  antenna_pattern: '',
  reuse: false,
  station_xpd_db: '',
  satellite_xpd_db: '',

  solve_for: 'none',
}

const RATE_LABELS: Record<RateKind, string> = {
  information_rate: 'Информационная скорость',
  symbol_rate: 'Символьная скорость',
  occupied_bandwidth: 'Занимаемая полоса',
}

export function parse(value: string, label: string): number {
  const parsed = Number(value.trim().replace(',', '.'))
  if (!Number.isFinite(parsed)) throw new Error(`Поле «${label}» должно быть числом`)
  return parsed
}

/** Обязательное число: пустое значение — ошибка с названием поля. */
export function required(value: string, label: string): number {
  if (value.trim() === '') throw new Error(`Поле «${label}» обязательно для заполнения`)
  return parse(value, label)
}

/** Необязательное число: пусто — AUTO, в запрос не попадает. */
export function optional(value: string, label: string): number | undefined {
  return value.trim() === '' ? undefined : parse(value, label)
}

export function coordinate(value: string, axis: Axis, label: string): number {
  if (value.trim() === '') throw new Error(`Поле «${label}» обязательно для заполнения`)
  const result = parseCoordinate(value, axis)
  if (!result.ok) throw new Error(`Поле «${label}»: ${result.error}`)
  return result.value
}

const POLARIZATION_NAMES = ['horizontal', 'vertical', 'circular'] as const

/** Поляризация из списка выбора; пустое значение — AUTO (круговая). */
function polarizationChoice(value: string): BudgetSite['polarization'] {
  return POLARIZATION_NAMES.find((name) => name === value)
}

function site(f: SiteForm, name: string): BudgetSite {
  return {
    latitude_deg: coordinate(f.latitude, 'lat', `Широта (${name})`),
    longitude_deg: coordinate(f.longitude, 'lon', `Долгота (${name})`),
    altitude_m: optional(f.altitude_m, `Высота (${name})`),
    frequency_ghz: required(f.frequency_ghz, `Частота (${name})`),
    polarization: polarizationChoice(f.polarization),
    polarization_tilt_deg: optional(f.polarization_tilt_deg, `Наклон поляризации (${name})`),
    antenna_diameter_m: required(f.antenna_diameter_m, `Диаметр антенны (${name})`),
    station_type: stationType(f.station_type, name),
    antenna_efficiency: optional(f.antenna_efficiency, `КПД антенны (${name})`),
    antenna_gain_dbi: optional(f.antenna_gain_dbi, `Усиление антенны (${name})`),
    coupling_loss_db: optional(f.coupling_loss_db, `Coupling loss (${name})`),
    pointing_error_deg: optional(f.pointing_error_deg, `Ошибка наведения (${name})`),
    mispoint_loss_db: optional(f.mispoint_loss_db, `Mispoint loss (${name})`),
    other_losses_db: optional(f.other_losses_db, `Прочие потери (${name})`),
  }
}

function stationType(value: string, name: string): 'VSAT' | 'HUB' | 'DEFAULT' {
  if (value !== 'VSAT' && value !== 'HUB' && value !== 'DEFAULT') throw new Error(`Тип станции (${name}): выберите VSAT, HUB или стандартную`)
  return value
}

/** Плотности помех: что не введено, берётся типовое значение; «не учитывать» отключает типовые; пустой блок не отправляется. */
function densitiesOf(f: DensityForm, name: string) {
  const values = {
    adjacent_channel_dbhz: optional(f.adjacent_channel_dbhz, `Csat/ACIo (${name})`),
    adjacent_satellite_dbhz: optional(f.adjacent_satellite_dbhz, `Csat/ASIo (${name})`),
    co_channel_dbhz: optional(f.co_channel_dbhz, `Csat/CCIo (${name})`),
  }
  if (f.none) return { ...values, none: true }
  return Object.values(values).every((v) => v === undefined) ? undefined : values
}

/** Скорость уходит в запрос тем полем, которое выбрал пользователь; при поиске скорости она может быть пустой. */
function rateFields(f: BudgetForm) {
  if (f.solve_for === 'information_rate' && f.rate_value.trim() === '') return {}
  const value = required(f.rate_value, RATE_LABELS[f.rate_kind])
  if (f.rate_kind === 'symbol_rate') return { symbol_rate_msps: value }
  if (f.rate_kind === 'occupied_bandwidth') return { occupied_bandwidth_mhz: value }
  return { information_rate_mbps: value }
}

export const SOLVE_CHOICES: [SolveChoice, string][] = [
  ['none', 'Ничего: рассчитать запас по введённым данным'],
  ['uplink_power', 'Мощность BUC / HPA (минимальную)'],
  ['uplink_antenna_diameter', 'Диаметр антенны uplink (при заданной мощности HPA)'],
  ['downlink_antenna_diameter', 'Диаметр антенны downlink (при заданной мощности uplink)'],
  ['information_rate', 'Максимальную скорость (при заданной мощности uplink)'],
]

/** Доступность задана по линиям (uplink и downlink), как в SatMaster: общая — их произведение. */
export function availabilityByLegs(f: BudgetForm): boolean {
  return f.uplink_availability_pct.trim() !== '' && f.downlink_availability_pct.trim() !== ''
}

/** Общая доступность из долей линий, % (null — доли не заданы или не числа). */
export function availabilityFromLegs(f: BudgetForm): number | null {
  if (!availabilityByLegs(f)) return null
  const up = Number(f.uplink_availability_pct.replace(',', '.'))
  const down = Number(f.downlink_availability_pct.replace(',', '.'))
  return Number.isFinite(up) && Number.isFinite(down) ? (up * down) / 100 : null
}

/** Что нужно ввести для выбранной задачи; пустая строка — всё в порядке. */
export function solveProblem(f: BudgetForm): string {
  if (f.solve_for === 'uplink_antenna_diameter' && f.power_mode !== 'hpa_power') {
    return 'Чтобы найти диаметр антенны uplink, задайте мощность HPA (BUC): в блоке «Мощность» выберите «Задать мощность HPA».'
  }
  if (f.overall_availability_pct.trim() === '' && !availabilityByLegs(f)) {
    if (f.solve_for !== 'none') {
      return 'Доступность оставлена пустой (AUTO): тогда именно она и ищется. Выберите в «Что подобрать» пункт «Ничего» или введите доступность.'
    }
    if (f.power_mode === 'sized' && f.carriers.trim() === '') {
      return 'Доступность AUTO: максимальная доступность ищется при заданной мощности. В блоке «Мощность» выберите «Задать EIRP» или «Задать мощность HPA», введите число несущих в транспондере (план загрузки: мощность следует из рабочей точки) либо введите доступность.'
    }
  }
  const needsPower = ['downlink_antenna_diameter', 'information_rate']
  if (needsPower.includes(f.solve_for) && f.power_mode === 'sized') {
    return 'Для этой задачи мощность uplink должна быть задана: в блоке «Мощность» выберите «Задать EIRP» или «Задать мощность HPA».'
  }
  return ''
}

/** Названия обязательных полей, которые сейчас пусты (для сводки над формой). */
export function missingRequired(f: BudgetForm): string[] {
  const missing: string[] = []
  const need = (value: string, label: string) => value.trim() === '' && missing.push(label)
  for (const [site, name] of [[f.uplink, 'Uplink'], [f.downlink, 'Downlink']] as const) {
    need(site.latitude, `Широта (${name})`)
    need(site.longitude, `Долгота (${name})`)
    need(site.frequency_ghz, `Частота (${name})`)
    need(site.antenna_diameter_m, `Диаметр антенны (${name})`)
  }
  need(f.satellite_longitude, 'Долгота спутника')
  need(f.sfd_reference_dbw_m2, 'SFD reference')
  need(f.g_over_t_uplink_db_k, 'G/T спутника (приём)')
  need(f.eirp_saturation_dbw, 'EIRP насыщения')
  need(f.bandwidth_mhz, 'Полоса транспондера')
  if (!(f.solve_for === 'information_rate')) need(f.rate_value, RATE_LABELS[f.rate_kind])
  if (f.threshold_mode !== 'modcod') need(f.threshold_value, f.threshold_mode === 'es_n0' ? 'Требуемый Es/N0' : 'Требуемый Eb/N0')
  need(f.standard, 'Стандарт ModCod')
  f.neighbours.forEach((n, i) => need(n.longitude, `Долгота соседнего спутника ${i + 1}`))
  if (f.power_mode !== 'sized' && f.solve_for !== 'uplink_power') need(f.power_value, f.power_mode === 'eirp' ? 'EIRP несущей' : 'Мощность HPA')
  return missing
}

function standard(value: string): 'DVB-S2' | 'DVB-S2X' {
  if (value !== 'DVB-S2' && value !== 'DVB-S2X') throw new Error('Поле «Стандарт ModCod» обязательно: выберите DVB-S2 или DVB-S2X')
  return value
}

function neighbour(n: NeighbourForm, index: number) {
  const label = (text: string) => `${text} (сосед ${index + 1})`
  return {
    longitude_deg: coordinate(n.longitude, 'lon', label('Долгота')),
    name: n.name.trim() === '' ? undefined : n.name.trim(),
    power_offset_db: optional(n.power_offset_db, label('Превышение мощности')),
    bandwidth_mhz: optional(n.bandwidth_mhz, label('Полоса')),
    center_offset_mhz: optional(n.center_offset_mhz, label('Смещение центра')),
    orthogonal_polarization: n.orthogonal ? true : undefined,
  }
}

/** Собирает запрос к /api/v1/budget. Бросает Error с названием поля, если обязательное пусто или значение не число. */
export function toBudgetRequest(f: BudgetForm): BudgetRequest {
  const problem = solveProblem(f)
  if (problem) throw new Error(problem)
  const power =
    f.solve_for === 'uplink_power'
      ? {}
      : f.power_mode === 'eirp'
        ? { eirp_dbw: required(f.power_value, 'EIRP несущей') }
        : f.power_mode === 'hpa_power'
          ? { hpa_power_w: required(f.power_value, 'Мощность HPA') }
          : {}
  const lnb =
    f.lnb_value.trim() === ''
      ? {}
      : f.lnb_kind === 'noise_figure'
        ? { lnb_noise_figure_db: parse(f.lnb_value, 'Шум-фактор LNB') }
        : { lnb_temperature_k: parse(f.lnb_value, 'Шумовая температура LNB') }
  return {
    uplink: {
      site: site(f.uplink, 'Uplink'),
      interference: densitiesOf(f.uplink_density, 'Uplink'),
      hpa_c_over_imo_dbhz: optional(f.hpa_c_over_imo_dbhz, 'HPA C/IMo'),
      hpa_type: f.hpa_type === '' ? undefined : f.hpa_type,
      hpa_output_backoff_db: optional(f.hpa_output_backoff_db, 'HPA output back-off'),
      power_control_db: optional(f.power_control_db, 'Доступная регулировка мощности'),
      carriers_per_hpa: optional(f.carriers_per_hpa, 'Несущих на HPA'),
      ...power,
    },
    downlink: {
      site: site(f.downlink, 'Downlink'),
      interference: densitiesOf(f.downlink_density, 'Downlink'),
      antenna_noise_temperature_k: optional(f.antenna_noise_temperature_k, 'Шум антенны'),
      ...lnb,
      reference_temperature_k: optional(f.reference_temperature_k, 'Опорная температура T0'),
      mean_radiating_temperature_k: optional(f.mean_radiating_temperature_k, 'Средняя радиационная температура'),
    },
    satellite: {
      longitude_deg: coordinate(f.satellite_longitude, 'lon', 'Долгота спутника'),
      transponder: {
        type: f.transponder_type === '' ? undefined : f.transponder_type,
        sfd_reference_dbw_m2: required(f.sfd_reference_dbw_m2, 'SFD reference'),
        g_over_t_reference_db_k: optional(f.g_over_t_reference_db_k, 'G/T reference'),
        g_over_t_uplink_db_k: required(f.g_over_t_uplink_db_k, 'G/T спутника (приём)'),
        attenuator_pad_db: optional(f.attenuator_pad_db, 'Attenuator pad'),
        eirp_saturation_dbw: required(f.eirp_saturation_dbw, 'EIRP насыщения'),
        bandwidth_mhz: required(f.bandwidth_mhz, 'Полоса транспондера'),
        ibo_total_db: optional(f.ibo_total_db, 'IBO total'),
        obo_total_db: optional(f.obo_total_db, 'OBO total'),
        c_over_im_db: optional(f.c_over_im_db, 'C/IM транспондера'),
        carriers: optional(f.carriers, 'Несущих в транспондере'),
        balanced: f.balanced ? true : undefined,
        c_over_im_falls_with_fade: f.c_over_im_falls_with_fade ? true : undefined,
        c_over_im_for_lone_carrier: f.c_over_im_for_lone_carrier ? undefined : false,
      },
    },
    carrier: {
      modem_id: f.modem_id === '' ? undefined : Number(f.modem_id),
      standard: standard(f.standard),
      modulation: f.modulation,
      fec_rate: f.fec_rate,
      ...rateFields(f),
      overhead_pct: optional(f.overhead_pct, 'Overhead'),
      spreading_gain_db: optional(f.spreading_gain_db, 'Spreading gain'),
      roll_off: optional(f.roll_off, 'Roll-off'),
      spacing_factor: optional(f.spacing_factor, 'Carrier spacing factor'),
      allocation_step_mhz: optional(f.allocation_step_mhz, 'Шаг выделения полосы'),
      implementation_loss_db: optional(f.implementation_loss_db, 'Implementation loss'),
      required_es_n0_db: f.threshold_mode === 'es_n0' ? required(f.threshold_value, 'Требуемый Es/N0') : undefined,
      required_eb_n0_db: f.threshold_mode === 'eb_n0' ? required(f.threshold_value, 'Требуемый Eb/N0') : undefined,
      system_margin_db: optional(f.system_margin_db, 'System margin'),
      pilots: f.pilots ? true : undefined,
    },
    availability: {
      // доступность обеих линий задана — общая из них (как в SatMaster), поле «Общая» тогда не участвует
      overall_pct: availabilityByLegs(f) ? undefined : optional(f.overall_availability_pct, 'Общая доступность'),
      uplink_pct: optional(f.uplink_availability_pct, 'Доступность uplink'),
      downlink_pct: optional(f.downlink_availability_pct, 'Доступность downlink'),
    },
    adjacent_satellites: f.neighbours.length === 0 ? undefined : f.neighbours.map(neighbour),
    typical_neighbours: f.typical_neighbours ? true : undefined,
    antenna_pattern: f.neighbours.length === 0 || f.antenna_pattern === '' ? undefined : (f.antenna_pattern as AntennaPattern),
    frequency_reuse: f.reuse
      ? {
          station_xpd_db: optional(f.station_xpd_db, 'XPD антенны станции'),
          satellite_xpd_db: optional(f.satellite_xpd_db, 'XPD антенны спутника'),
        }
      : undefined,
    rainfall_map: f.rainfall_map,
    solve_for: f.solve_for === 'none' || f.solve_for === 'availability' ? undefined : f.solve_for, // AUTO-доступность сервер понимает сам
  }
}

const text = (value: number | string | null | undefined): string => (value === null || value === undefined ? '' : String(value))

function siteForm(s: BudgetSite): SiteForm {
  return {
    latitude: formatCoordinate(s.latitude_deg, 'lat'),
    longitude: formatCoordinate(s.longitude_deg, 'lon'),
    altitude_m: text(s.altitude_m),
    frequency_ghz: text(s.frequency_ghz),
    polarization: s.polarization ?? '',
    polarization_tilt_deg: text(s.polarization_tilt_deg),
    antenna_diameter_m: text(s.antenna_diameter_m),
    station_type: s.station_type ?? 'VSAT',
    antenna_efficiency: text(s.antenna_efficiency),
    antenna_gain_dbi: text(s.antenna_gain_dbi),
    coupling_loss_db: text(s.coupling_loss_db),
    pointing_error_deg: text(s.pointing_error_deg),
    mispoint_loss_db: text(s.mispoint_loss_db),
    other_losses_db: text(s.other_losses_db),
  }
}

function densityForm(d: InterferenceDensities | null | undefined): DensityForm {
  return {
    none: d?.none === true,
    adjacent_channel_dbhz: text(d?.adjacent_channel_dbhz),
    adjacent_satellite_dbhz: text(d?.adjacent_satellite_dbhz),
    co_channel_dbhz: text(d?.co_channel_dbhz),
  }
}

/** Обратное к toBudgetRequest: поля формы по сохранённому запросу (null и отсутствие значения — AUTO, пустая строка). */
export function fromBudgetRequest(r: BudgetRequest): BudgetForm {
  const { uplink: up, downlink: down, satellite: sat, carrier: c } = r
  const t = sat.transponder
  const rate: [RateKind, number | null | undefined] =
    c.symbol_rate_msps != null
      ? ['symbol_rate', c.symbol_rate_msps]
      : c.occupied_bandwidth_mhz != null
        ? ['occupied_bandwidth', c.occupied_bandwidth_mhz]
        : ['information_rate', c.information_rate_mbps]
  const power: [PowerMode, number | null | undefined] =
    up.eirp_dbw != null ? ['eirp', up.eirp_dbw] : up.hpa_power_w != null ? ['hpa_power', up.hpa_power_w] : ['sized', undefined]
  const lnbIsTemperature = down.lnb_temperature_k != null
  return {
    uplink: siteForm(up.site),
    uplink_density: densityForm(up.interference),
    hpa_c_over_imo_dbhz: text(up.hpa_c_over_imo_dbhz),
    hpa_type: text(up.hpa_type),
    hpa_output_backoff_db: text(up.hpa_output_backoff_db),
    power_control_db: text(up.power_control_db),
    carriers_per_hpa: text(up.carriers_per_hpa),
    power_mode: power[0],
    power_value: text(power[1]),

    downlink: siteForm(down.site),
    downlink_density: densityForm(down.interference),
    antenna_noise_temperature_k: text(down.antenna_noise_temperature_k),
    lnb_kind: lnbIsTemperature ? 'temperature' : 'noise_figure',
    lnb_value: text(lnbIsTemperature ? down.lnb_temperature_k : down.lnb_noise_figure_db),
    reference_temperature_k: text(down.reference_temperature_k),
    mean_radiating_temperature_k: text(down.mean_radiating_temperature_k),

    satellite_id: '',
    satellite_name: '',
    satellite_longitude: formatCoordinate(sat.longitude_deg, 'lon'),
    transponder_type: text(t.type),
    sfd_reference_dbw_m2: text(t.sfd_reference_dbw_m2),
    g_over_t_reference_db_k: text(t.g_over_t_reference_db_k),
    g_over_t_uplink_db_k: text(t.g_over_t_uplink_db_k),
    attenuator_pad_db: text(t.attenuator_pad_db),
    eirp_saturation_dbw: text(t.eirp_saturation_dbw),
    bandwidth_mhz: text(t.bandwidth_mhz),
    ibo_total_db: text(t.ibo_total_db),
    obo_total_db: text(t.obo_total_db),
    c_over_im_db: text(t.c_over_im_db),
    carriers: text(t.carriers),
    balanced: t.balanced === true,
    c_over_im_falls_with_fade: t.c_over_im_falls_with_fade === true,
    c_over_im_for_lone_carrier: t.c_over_im_for_lone_carrier !== false,

    modem_id: text(c.modem_id),
    standard: c.standard ?? 'DVB-S2',
    modulation: c.modulation,
    fec_rate: c.fec_rate,
    rate_kind: rate[0],
    rate_value: text(rate[1]),
    overhead_pct: text(c.overhead_pct),
    spreading_gain_db: text(c.spreading_gain_db),
    roll_off: text(c.roll_off),
    spacing_factor: text(c.spacing_factor),
    allocation_step_mhz: text(c.allocation_step_mhz),
    implementation_loss_db: text(c.implementation_loss_db),
    threshold_mode: c.required_es_n0_db != null ? 'es_n0' : c.required_eb_n0_db != null ? 'eb_n0' : 'modcod',
    threshold_value: text(c.required_es_n0_db ?? c.required_eb_n0_db),
    system_margin_db: text(c.system_margin_db),
    pilots: c.pilots === true,

    // solve_for = availability — доступность искали (AUTO): введённое число было лишь стартовым и значения не имело
    overall_availability_pct: r.solve_for === 'availability' ? '' : text(r.availability.overall_pct),
    uplink_availability_pct: text(r.availability.uplink_pct),
    downlink_availability_pct: text(r.availability.downlink_pct),
    rainfall_map: r.rainfall_map,
    typical_neighbours: r.typical_neighbours === true,

    neighbours: (r.adjacent_satellites ?? []).map((n) => ({
      longitude: formatCoordinate(n.longitude_deg, 'lon'),
      name: text(n.name),
      power_offset_db: text(n.power_offset_db),
      bandwidth_mhz: text(n.bandwidth_mhz),
      center_offset_mhz: text(n.center_offset_mhz),
      orthogonal: n.orthogonal_polarization === true,
    })),
    antenna_pattern: text(r.antenna_pattern),
    reuse: r.frequency_reuse != null,
    station_xpd_db: text(r.frequency_reuse?.station_xpd_db),
    satellite_xpd_db: text(r.frequency_reuse?.satellite_xpd_db),

    solve_for: r.solve_for === 'availability' ? 'none' : (r.solve_for ?? 'none'),
  }
}

const num = (value: number | null | undefined): string => (value === null || value === undefined ? '' : String(value))

/** Поля формы, которые заполняет сохранённый профиль спутника (то, чего в профиле нет, не трогается). */
export function applySatelliteProfile(profile: SatelliteProfileData | null): Partial<BudgetForm> {
  if (profile === null) return {}
  const fields: Partial<BudgetForm> = {}
  const set = <K extends keyof BudgetForm>(key: K, value: string) => {
    if (value !== '') fields[key] = value as BudgetForm[K]
  }
  set('sfd_reference_dbw_m2', num(profile.sfd_reference_dbw_m2))
  set('g_over_t_uplink_db_k', num(profile.g_over_t_uplink_db_k))
  set('eirp_saturation_dbw', num(profile.eirp_saturation_dbw))
  set('bandwidth_mhz', num(profile.bandwidth_mhz))
  set('transponder_type', profile.transponder_type ?? '')
  set('g_over_t_reference_db_k', num(profile.g_over_t_reference_db_k))
  set('attenuator_pad_db', num(profile.attenuator_pad_db))
  set('ibo_total_db', num(profile.ibo_total_db))
  set('obo_total_db', num(profile.obo_total_db))
  set('c_over_im_db', num(profile.c_over_im_db))
  return fields
}

/** Параметры транспондера из формы для сохранения в базе; пустое поле — «не задано». */
export function profileFromForm(f: BudgetForm): SatelliteProfileData {
  const value = (text: string, label: string) => optional(text, label) ?? null
  const type = f.transponder_type
  if (type !== '' && type !== 'TWTA' && type !== 'LTWTA' && type !== 'SSPA') throw new Error('Тип усилителя транспондера: TWTA, LTWTA или SSPA')
  return {
    sfd_reference_dbw_m2: value(f.sfd_reference_dbw_m2, 'SFD reference'),
    g_over_t_uplink_db_k: value(f.g_over_t_uplink_db_k, 'G/T спутника (приём)'),
    eirp_saturation_dbw: value(f.eirp_saturation_dbw, 'EIRP насыщения'),
    bandwidth_mhz: value(f.bandwidth_mhz, 'Полоса транспондера'),
    transponder_type: type === '' ? null : type,
    g_over_t_reference_db_k: value(f.g_over_t_reference_db_k, 'G/T reference'),
    attenuator_pad_db: value(f.attenuator_pad_db, 'Attenuator pad'),
    ibo_total_db: value(f.ibo_total_db, 'IBO total'),
    obo_total_db: value(f.obo_total_db, 'OBO total'),
    c_over_im_db: value(f.c_over_im_db, 'C/IM транспондера'),
    note: '',
  }
}

/**
 * Сохранённая форма бюджета перед слиянием со значениями по умолчанию:
 *  * соседние спутники дополняются полями, которых в записи нет (у списка нет образца в умолчаниях — он пуст);
 *  * форма, сохранённая до 2026-10-29 (в ней ещё нет поля pilots): тогда C/IM одной несущей по умолчанию был выключен,
 *    а теперь включён, как у SatMaster, — старое «выключено» было умолчанием, а не выбором, и заменяется новым умолчанием.
 */
export const upgradeStoredBudgetForm = (stored: Record<string, unknown>) => ({
  ...stored,
  neighbours: Array.isArray(stored.neighbours) ? stored.neighbours.map((n) => mergeDefaults(emptyNeighbour(), n)) : [],
  ...('pilots' in stored ? {} : { c_over_im_for_lone_carrier: defaultBudgetForm.c_over_im_for_lone_carrier }),
})
