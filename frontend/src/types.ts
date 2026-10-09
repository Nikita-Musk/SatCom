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
