/** Что программа выбрала сама для незаполненного поля. */
export interface Assumption {
  key: string
  value: number | string | null
  unit: string
  source: 'typical' | 'itu_map' | 'computed' | 'not_accounted'
}

/** Диапазон расчёта: по нему подставляются типовые значения. */
export type Band = 'C' | 'Ku'

export type BackoffSource = 'input' | 'curve' | 'modcod' | 'balanced' | 'spare_power' | 'power_limited' | 'typical'

/** Станция: обязательны координаты, частота и диаметр; остальное необязательно (AUTO). */
export interface BudgetSite {
  latitude_deg: number
  longitude_deg: number
  altitude_m?: number
  frequency_ghz: number
  polarization?: 'horizontal' | 'vertical' | 'circular'
  polarization_tilt_deg?: number
  antenna_diameter_m: number
  station_type?: 'VSAT' | 'HUB' | 'DEFAULT'
  antenna_efficiency?: number
  antenna_gain_dbi?: number
  coupling_loss_db?: number
  pointing_error_deg?: number
  mispoint_loss_db?: number
  other_losses_db?: number
}

export interface InterferenceDensities {
  adjacent_channel_dbhz?: number
  adjacent_satellite_dbhz?: number
  co_channel_dbhz?: number
  none?: boolean
}

export interface AdjacentSatelliteParams {
  longitude_deg: number
  name?: string
  power_offset_db?: number
  bandwidth_mhz?: number
  center_offset_mhz?: number
  orthogonal_polarization?: boolean
}

export interface FrequencyReuseParams {
  station_xpd_db?: number
  satellite_xpd_db?: number
}

export type AntennaPattern = 'ITU-R S.580-6' | 'ITU-R S.465-6'

export interface BudgetRequest {
  uplink: {
    site: BudgetSite
    interference?: InterferenceDensities
    hpa_c_over_imo_dbhz?: number
    hpa_output_backoff_db?: number
    hpa_type?: string
    power_control_db?: number
    carriers_per_hpa?: number
    eirp_dbw?: number
    hpa_power_w?: number
  }
  downlink: {
    site: BudgetSite
    interference?: InterferenceDensities
    antenna_noise_temperature_k?: number
    lnb_noise_figure_db?: number
    lnb_temperature_k?: number
    reference_temperature_k?: number
    mean_radiating_temperature_k?: number
  }
  satellite: {
    longitude_deg: number
    transponder: {
      type?: string
      sfd_reference_dbw_m2: number
      g_over_t_reference_db_k?: number
      g_over_t_uplink_db_k: number
      attenuator_pad_db?: number
      eirp_saturation_dbw: number
      bandwidth_mhz: number
      ibo_total_db?: number
      obo_total_db?: number
      c_over_im_db?: number
      c_over_im_falls_with_fade?: boolean
      c_over_im_for_lone_carrier?: boolean
      carriers?: number
      balanced?: boolean
    }
  }
  carrier: {
    modem_id?: number
    standard: 'DVB-S2' | 'DVB-S2X'
    modulation: string
    fec_rate: string
    information_rate_mbps?: number
    symbol_rate_msps?: number
    occupied_bandwidth_mhz?: number
    overhead_pct?: number
    spreading_gain_db?: number
    roll_off?: number
    spacing_factor?: number
    allocation_step_mhz?: number
    implementation_loss_db?: number
    required_es_n0_db?: number
    required_eb_n0_db?: number
    system_margin_db?: number
    pilots?: boolean
  }
  availability: { overall_pct?: number; uplink_pct?: number; downlink_pct?: number }
  adjacent_satellites?: AdjacentSatelliteParams[]
  typical_neighbours?: boolean
  antenna_pattern?: AntennaPattern
  frequency_reuse?: FrequencyReuseParams
  rainfall_map: string
  band?: Band
  solve_for?: SolveFor
}

export type SolveFor =
  | 'uplink_power'
  | 'uplink_antenna_diameter'
  | 'downlink_antenna_diameter'
  | 'information_rate'
  | 'availability'

export interface Solution {
  target: SolveFor
  unit: string
  value: number
  status: 'solved' | 'at_limit' | 'not_reachable'
  margin_db: number
  range_low: number | null
  range_high: number | null
}

export interface Attenuation {
  gaseous_db: number
  scintillation_db: number
  cloud_db: number
  rain_db: number
  total_db: number
}

export interface InterferenceBreakdown {
  adjacent_channel_db: number | null
  adjacent_satellite_db: number | null
  co_channel_db: number | null
  intermodulation_db: number | null
  cross_polar_db: number | null
}

export interface UplinkCase {
  eirp_dbw: number
  power_control_used_db: number
  ibo_total_db: number
  ibo_per_carrier_db: number
  mispoint_db: number
  fspl_db: number
  attenuation: Attenuation
  other_losses_db: number
  c_over_no_dbhz: number
  c_over_n_db: number
  interference: InterferenceBreakdown
  c_over_ni_db: number
  eb_over_nio_db: number
}

export interface DownlinkCase {
  eirp_saturation_dbw: number
  obo_total_db: number
  obo_per_carrier_db: number
  eirp_per_carrier_dbw: number
  mispoint_db: number
  fspl_db: number
  attenuation: Attenuation
  other_losses_db: number
  noise_increase_db: number
  degradation_db: number
  system_noise_k: number
  g_over_t_db_k: number
  c_over_no_dbhz: number
  c_over_n_db: number
  interference: InterferenceBreakdown
  c_over_ni_db: number
  eb_over_nio_db: number
}

export interface EndToEnd {
  c_over_no_dbhz: number
  c_over_n_db: number
  interference: InterferenceBreakdown
  c_over_i_db: number | null
  c_over_n0io_dbhz: number
  c_over_ni_db: number
  eb_over_nio_db: number
  implementation_loss_db: number
  system_margin_db: number
  net_es_over_nio_db: number
  required_es_over_nio_db: number
  excess_margin_db: number
}

export interface BudgetCase {
  name: string
  uplink: UplinkCase
  downlink: DownlinkCase
  end_to_end: EndToEnd
  eirp_density: { flange_transmit_dbw_hz: number; satellite_dbw_hz: number; flange_receive_dbw_hz: number }
}

export interface LegGeneral {
  elevation_deg: number
  azimuth_deg: number
  distance_km: number
  delay_s: number
  antenna_efficiency_pct: number
  antenna_gain_dbi: number
  availability_pct: number
  downtime_hours: number
  worst_month_availability_pct: number
  worst_month_downtime_hours: number
  xpd_rain_db: number | null
}

export interface AdjacentLeg {
  visible: boolean
  separation_deg: number
  discrimination_db: number | null
  overlap_pct: number
  csat_over_asio_dbhz: number | null
}

export interface AdjacentSatelliteResult {
  name: string
  longitude_deg: number
  pattern: string
  orthogonal_polarization: boolean
  /** Типовой сосед на ±2° (список не задан), а не реальный спутник. */
  nominal?: boolean
  uplink: AdjacentLeg
  downlink: AdjacentLeg
}

/** Предел применимости результата: warning — вышли за диапазон, проверенный по SatMaster; info — допущение, о котором стоит знать. */
export interface ValidityNote {
  code: string
  severity: 'info' | 'warning'
  message: string
}

export interface BudgetResponse {
  mode: 'sized' | 'eirp' | 'hpa_power'
  solution: Solution | null
  assumptions: Assumption[]
  validity?: ValidityNote[]
  adjacent_satellites: AdjacentSatelliteResult[]
  derived: {
    effective_sfd_dbw_m2: number
    antenna_noise_k: number
    transponder_ibo_db: number
    transponder_obo_db: number
    transponder_backoff_source: BackoffSource
    hpa_ibo_db: number
    hpa_obo_db: number
    hpa_backoff_source: BackoffSource
    spectral_efficiency: number
    fec_rate_effective: number
    required_es_n0_db: number
    required_eb_n0_db: number
    uplink_availability_pct: number
    band?: string | null
    downlink_availability_pct: number
  }
  saturation: {
    gain_1m2_db: number
    uplink_c_over_no_dbhz: number
    downlink_c_over_no_dbhz: number
    total_c_over_no_dbhz: number
    uplink_eirp_for_saturation_dbw: number
  }
  uplink_general: LegGeneral
  downlink_general: LegGeneral
  cases: BudgetCase[]
  station_power: {
    eirp_per_carrier_dbw: number
    power_control_db: number
    total_eirp_dbw: number
    antenna_gain_dbi: number
    flange_power_dbw: number
    hpa_output_backoff_db: number
    waveguide_loss_db: number
    carriers_per_hpa: number
    hpa_power_dbw: number
    hpa_power_w: number
  }
  space_segment: {
    overall_availability_pct: number
    information_rate_mbps: number
    information_rate_with_overhead_mbps: number
    transmit_rate_mbps: number
    symbol_rate_msps: number
    noise_bandwidth_dbhz: number
    occupied_bandwidth_mhz: number
    minimum_allocated_bandwidth_mhz: number
    allocated_bandwidth_mhz: number
    link_efficiency_bps_hz: number
    bandwidth_used_pct: number
    used_power_dbw: number
    power_used_pct: number
    max_carriers: number
    limited_by: string
    power_equivalent_bandwidth_mhz: number
    /** false: несущей нужно больше полосы или мощности, чем есть в транспондере, связь невозможна. */
    fits_transponder: boolean
  }
  link_works: boolean
}

// --- сценарии ----------------------------------------------------------------------------

export interface ScenarioSummary {
  id: number
  name: string
  description: string
  updated_at: string
}

export interface ScenarioOut extends ScenarioSummary {
  created_at: string
  /** null — сценарий сохранён в старом формате (бюджет одной станции) и не открывается */
  request: BudgetRequest | null
  legacy: boolean
}

// --- анализ ------------------------------------------------------------------------------

export interface SweepParameterInfo {
  key: string
  label: string
  unit: string
  current_value: number | null
}

export interface AnalysisMetrics {
  worst_excess_margin_db: number
  hpa_power_w: number
  uplink_eirp_dbw: number
  clear_c_over_n_db: number
  information_rate_mbps: number
  allocated_bandwidth_mhz: number
  bandwidth_used_pct: number
  power_used_pct: number
  link_works: boolean
}

export interface SweepPoint extends AnalysisMetrics {
  value: number
}

export interface SweepFailure {
  value: number
  error: string
}

export interface SweepResult {
  parameter: SweepParameterInfo
  mode: 'sized' | 'eirp' | 'hpa_power'
  points: SweepPoint[]
  failures: SweepFailure[]
}

export interface ModCodRow {
  modulation: string
  fec_rate: string
  spectral_efficiency: number
  required_es_over_no_db: number | null
  metrics: AnalysisMetrics | null
  is_viable: boolean | null
  error: string | null
}

export interface ModCodTable {
  mode: 'sized' | 'eirp' | 'hpa_power'
  target_margin_db: number
  rows: ModCodRow[]
  best_index: number | null
}

// --- справочники -------------------------------------------------------------------------

export interface SatelliteProfileData {
  sfd_reference_dbw_m2: number | null
  g_over_t_uplink_db_k: number | null
  eirp_saturation_dbw: number | null
  bandwidth_mhz: number | null
  transponder_type: 'TWTA' | 'LTWTA' | 'SSPA' | null
  g_over_t_reference_db_k: number | null
  attenuator_pad_db: number | null
  ibo_total_db: number | null
  obo_total_db: number | null
  c_over_im_db: number | null
  note: string
}

export interface SatelliteInfo {
  id: number
  name: string
  norad_id: number
  longitude_deg: number
  inclination_deg: number
  drift_deg_per_day: number
  station_kept: boolean
  profile: SatelliteProfileData | null
}

export interface CountryInfo {
  iso: string
  name: string
  name_en: string
  continent: string
}

export interface PlaceInfo {
  id: number
  name: string
  name_en: string
  latitude_deg: number
  longitude_deg: number
  elevation_m: number | null
  population: number
}

/** Город, найденный поиском, со страной. */
export interface PlaceMatchInfo extends PlaceInfo {
  country_iso: string
  country_name_en: string
}

/** Спутник каталога рядом со слотом: возможный сосед (в каталоге есть положения, но нет полос и покрытия). */
export interface NeighbourCandidate {
  id: number
  name: string
  norad_id: number
  longitude_deg: number
  separation_deg: number
  east: boolean
}

// --- сверка с отчётом SatMaster Pro ---------------------------------------------------------

/** printed — погода из отчёта (сравниваются только формулы), itu — наша погода ITU-R с долей SatMaster, sized — доля тоже подбирается. */
export type SatmasterWeather = 'printed' | 'itu' | 'sized'

export interface ComparisonRow {
  section: string
  label: string
  /** Clear / Rain Up / Rain Dn, Up / Down или пусто для одиночного значения */
  column: string
  reported: number
  ours: number | null
  difference: number | null
  tolerance: number
  ok: boolean
  /** Причина известного расхождения, которое мы не воспроизводим; пусто у обычной строки */
  known: string
}

export interface SatmasterCompareResult {
  weather: SatmasterWeather
  title: Record<string, string>
  rows: ComparisonRow[]
  mismatches: number
  known_differences: number
  notes: string[]
  request: BudgetRequest
  budget: BudgetResponse
}

/** Одно из значений, выбранных программой сама, и насколько результат сдвинется при его разумном отклонении. */
export interface SensitivityItem {
  key: string
  label: string
  unit: string
  base_value: number
  step: number
  margin_change_minus_db: number | null
  margin_change_plus_db: number | null
  power_equivalent_db: number
}

export interface SensitivityResult {
  hpa_power_w: number
  worst_margin_db: number
  margin_per_power_db: number
  spread_db: number
  items: SensitivityItem[]
  note: string
}
