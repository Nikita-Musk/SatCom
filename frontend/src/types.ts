export interface TransmitSide {
  tx_power_w: number
  tx_losses_db: number
  antenna_diameter_m: number
  antenna_efficiency: number
}

export interface ReceiveSide {
  antenna_diameter_m: number
  antenna_efficiency: number
  noise_figure_db: number
  line_loss_db: number
  antenna_noise_temp_k: number
}

export interface PropagationParams {
  ground_station: { latitude_deg: number; longitude_deg: number; altitude_m: number }
  satellite_position: { longitude_deg: number; altitude_km: number }
  availability_pct: number
  climate_zone: string
  elevation_deg?: number
  slant_range_km?: number
}

export interface LinkParams {
  frequency_ghz: number
  bandwidth_hz: number
  modulation: string
  fec_rate: string
  roll_off_factor: number
  implementation_margin_db: number
}

export interface LinkBudgetRequest {
  transmit_side: TransmitSide
  receive_side: ReceiveSide
  propagation: PropagationParams
  link_params: LinkParams
}

export interface LinkBudgetResponse {
  geometry: { elevation_deg: number; slant_range_km: number; propagation_delay_ms: number }
  transmit: { tx_power_dbw: number; antenna_gain_dbi: number; eirp_dbw: number }
  path: {
    fspl_db: number
    atmospheric_loss_db: number
    rain_loss_db: number
    total_path_loss_db: number
  }
  receive: {
    antenna_gain_dbi: number
    receive_noise_temp_k: number
    system_noise_temp_k: number
    g_over_t_db_k: number
  }
  performance: {
    cn_db: number
    cn0_db_hz: number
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
