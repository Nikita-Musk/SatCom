import type { BudgetResponse, ValidityNote } from './budgetTypes'

export type NetworkTask = 'rates_given' | 'fill_transponder'
export type Topology = 'point_to_point'

export interface NetworkStationParams {
  name: string
  latitude_deg: number
  longitude_deg: number
  altitude_m?: number
  antenna_diameter_m: number
  tx_frequency_ghz: number
  rx_frequency_ghz: number
  station_type?: 'VSAT' | 'HUB' | 'DEFAULT'
  antenna_efficiency?: number
  coupling_loss_db?: number
  mispoint_loss_db?: number
  hpa_power_w?: number
  max_hpa_power_w?: number
  antenna_noise_temperature_k?: number
  lnb_noise_figure_db?: number
}

export interface NetworkCarrierParams {
  modem_id?: number
  standard: 'DVB-S2' | 'DVB-S2X'
  modulation?: string
  fec_rate?: string
  information_rate_mbps?: number
  roll_off?: number
}

export interface NetworkLinkParams {
  source: string
  destination: string
  carrier: NetworkCarrierParams
  availability_pct?: number
  weight?: number
}

export interface NetworkRequest {
  topology: Topology
  task: NetworkTask
  satellite: {
    longitude_deg: number
    transponder: {
      type?: string
      sfd_reference_dbw_m2: number
      g_over_t_uplink_db_k: number
      eirp_saturation_dbw: number
      bandwidth_mhz: number
      obo_total_db?: number
    }
  }
  free_bandwidth_mhz?: number
  stations: NetworkStationParams[]
  links: NetworkLinkParams[]
  availability: { overall_pct?: number }
  rainfall_map: string
}

export interface NetworkRow {
  direction: string
  source: string
  destination: string
  antennas_m: string
  overall_availability_pct: number
  hpa_power_w: number
  hpa_limit_w: number | null
  effective_sfd_dbw_m2: number
  allocated_bandwidth_mhz: number
  peb_mhz: number
  information_rate_mbps: number
  standard: string
  modcod: string
  roll_off: number
  link_efficiency_bps_hz: number
  margin_db: number
  link_works: boolean
}

export interface TransponderTotals {
  carriers: number
  bandwidth_mhz: number
  free_bandwidth_mhz: number
  used_bandwidth_mhz: number
  used_bandwidth_pct: number
  used_peb_mhz: number
  used_peb_pct: number
  limited_by: 'Bandwidth' | 'Power' | 'Balanced' | 'BUC'
  ibo_db: number
  obo_db: number
  c_over_im_db: number | null
  operating_point: 'balanced' | 'spare_power' | 'power_limited' | 'given'
}

export interface StationBuc {
  station: string
  antenna_diameter_m: number
  carriers: number
  power_w: number
  limit_w: number | null
  share_of_limit_pct: number | null
}

export interface BucSummary {
  stations: StationBuc[]
  max_power_w: number
  max_station: string
}

export interface NetworkResponse {
  topology: Topology
  task: NetworkTask
  rows: NetworkRow[]
  transponder: TransponderTotals
  buc: BucSummary
  links: BudgetResponse[]
  notes: string[]
  validity: ValidityNote[]
  network_works: boolean
}
