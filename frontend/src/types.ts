export interface AmplifierParams {
  type: string
  ibo_db?: number
}

export interface TransmitSide {
  tx_power_w: number
  tx_losses_db: number
  antenna_diameter_m: number
  antenna_efficiency: number
  pointing_error_deg: number
  polarization_error_deg: number
  amplifier?: AmplifierParams
}

export interface ReceiveSide {
  antenna_diameter_m: number
  antenna_efficiency: number
  noise_figure_db: number
  line_loss_db: number
  antenna_noise_temp_k: number
  pointing_error_deg: number
  polarization_error_deg: number
}

export interface SatelliteParams {
  eirp_dbw: number
  g_over_t_db_k: number
}

export interface PropagationParams {
  ground_station: { latitude_deg: number; longitude_deg: number; altitude_m: number }
  satellite_position: { longitude_deg: number; altitude_km?: number }
  availability_pct: number
  polarization_tilt_deg: number
}

export interface LinkParams {
  modem_id?: number
  uplink_frequency_ghz: number
  downlink_frequency_ghz: number
  bandwidth_hz: number
  modulation: string
  fec_rate: string
  roll_off_factor: number
  implementation_margin_db: number
}

export interface LinkBudgetRequest {
  transmit_side: TransmitSide
  receive_side: ReceiveSide
  satellite: SatelliteParams
  propagation: PropagationParams
  link_params: LinkParams
  interference: {
    name: string
    c_over_i_db: number
    bandwidth_mhz?: number
    center_offset_mhz: number
  }[]
  adjacent_satellites: {
    name?: string
    longitude_deg: number
    eirp_dbw: number
    bandwidth_mhz?: number
    center_offset_mhz: number
    orthogonal_polarization: boolean
  }[]
  frequency_reuse?: { station_xpd_db: number; satellite_xpd_db: number }
  antenna_pattern: string
}

export interface StationLosses {
  pointing_db: number
  polarization_db: number
}

export interface AmplifierResult {
  type: string
  saturated_power_dbw: number
  ibo_db: number
  obo_db: number
  output_power_dbw: number
}

export interface PathResult {
  fspl_db: number
  atmospheric_loss_db: number
  rain_loss_db: number
  cloud_loss_db: number
  scintillation_loss_db: number
  atmospheric_total_db: number
  total_path_loss_db: number
}

export interface LinkBudgetResponse {
  geometry: {
    elevation_deg: number
    azimuth_deg: number | null
    slant_range_km: number
    propagation_delay_ms: number
  }
  uplink: {
    frequency_ghz: number
    transmit: {
      tx_power_dbw: number
      antenna_gain_dbi: number
      eirp_dbw: number
      amplifier: AmplifierResult | null
    }
    path: PathResult
    losses: StationLosses
    satellite_g_over_t_db_k: number
    cn_db: number
  }
  downlink: {
    frequency_ghz: number
    satellite_eirp_dbw: number
    path: PathResult
    losses: StationLosses
    receive: {
      antenna_gain_dbi: number
      antenna_noise_temp_k: number
      receive_noise_temp_k: number
      system_noise_temp_k: number
      g_over_t_db_k: number
      g_over_t_clear_sky_db_k: number
    }
    cn_db: number
  }
  performance: {
    cn_uplink_db: number
    cn_downlink_db: number
    contributions: { name: string; cn_db: number | null; overlap_pct: number; note: string }[]
    cn_db: number
    cn0_db_hz: number
    symbol_rate_msps: number
    bit_rate_mbps: number
    eb_n0_db: number
    required_eb_n0_db: number
    implementation_margin_db: number
    link_margin_db: number
    is_viable: boolean
  }
}

export interface ModCodInfo {
  modulation: string
  fec_rate: string
  spectral_efficiency: number
  ideal_es_n0_db: number
}

export interface ModemInfo {
  id: number
  name: string
  manufacturer: string
  source: string
  modcod_count: number
  min_symbol_rate_msps: number | null
  max_symbol_rate_msps: number | null
}

export interface ScenarioSummary {
  id: number
  name: string
  description: string
  updated_at: string
}

export interface ScenarioOut extends ScenarioSummary {
  created_at: string
  request: LinkBudgetRequest
}

export interface SweepParameterInfo {
  key: string
  label: string
  unit: string
  current_value: number | null
}

export interface SweepPoint {
  value: number
  link_margin_db: number | null
  cn_db: number | null
  cn_uplink_db: number | null
  cn_downlink_db: number | null
  eb_n0_db: number | null
  bit_rate_mbps: number | null
  is_viable: boolean | null
  error: string | null
}

export interface SweepResult {
  parameter: SweepParameterInfo
  points: SweepPoint[]
}

export interface ModCodRow {
  modulation: string
  fec_rate: string
  spectral_efficiency: number
  required_eb_n0_db: number | null
  bit_rate_mbps: number | null
  link_margin_db: number | null
  is_viable: boolean | null
  error: string | null
}

export interface ModCodTable {
  target_margin_db: number
  rows: ModCodRow[]
  best_index: number | null
}

export interface SolveResult {
  parameter: SweepParameterInfo
  status: 'solved' | 'not_bracketed' | 'error'
  value: number | null
  link_margin_db: number | null
  margin_at_low_db: number | null
  margin_at_high_db: number | null
  message: string
}
