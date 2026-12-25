export interface ModCodInfo {
  modulation: string
  fec_rate: string
  spectral_efficiency: number
  ideal_es_n0_db: number
  /** Csat/(N0·Rs) через жёсткий ограничитель; только у ModCod, добавленных DVB-S2X */
  csat_hard_limiter_db?: number | null
  plframe_efficiency?: number | null
  plframe_efficiency_pilots?: number | null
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
