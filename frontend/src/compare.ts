import type { LinkBudgetResponse } from './types'

export interface ComparisonMetric {
  label: string
  unit: string
  value: (r: LinkBudgetResponse) => number
  /** Что считать лучшим значением в строке; undefined — не подсвечивать. */
  better?: 'higher' | 'lower'
}

export const COMPARISON_METRICS: ComparisonMetric[] = [
  { label: 'Угол места', unit: '°', value: (r) => r.geometry.elevation_deg },
  { label: 'EIRP станции', unit: 'дБВт', value: (r) => r.uplink.transmit.eirp_dbw, better: 'higher' },
  { label: 'Потери на трассе Uplink', unit: 'дБ', value: (r) => r.uplink.path.total_path_loss_db, better: 'lower' },
  { label: 'Потери на трассе Downlink', unit: 'дБ', value: (r) => r.downlink.path.total_path_loss_db, better: 'lower' },
  { label: 'G/T станции', unit: 'дБ/К', value: (r) => r.downlink.receive.g_over_t_db_k, better: 'higher' },
  { label: 'C/N Uplink', unit: 'дБ', value: (r) => r.performance.cn_uplink_db, better: 'higher' },
  { label: 'C/N Downlink', unit: 'дБ', value: (r) => r.performance.cn_downlink_db, better: 'higher' },
  { label: 'C/N суммарный', unit: 'дБ', value: (r) => r.performance.cn_db, better: 'higher' },
  { label: 'Информационная скорость', unit: 'Мбит/с', value: (r) => r.performance.bit_rate_mbps, better: 'higher' },
  { label: 'Требуемый Eb/N0', unit: 'дБ', value: (r) => r.performance.required_eb_n0_db },
  { label: 'Eb/N0', unit: 'дБ', value: (r) => r.performance.eb_n0_db, better: 'higher' },
  { label: 'Запас по линии', unit: 'дБ', value: (r) => r.performance.link_margin_db, better: 'higher' },
]

/** Индекс лучшего значения в строке или null (если лучшего нет или все значения равны). */
export function bestIndex(values: number[], better: ComparisonMetric['better']): number | null {
  if (!better || values.length < 2) return null
  const target = better === 'higher' ? Math.max(...values) : Math.min(...values)
  if (values.every((v) => v === target)) return null
  return values.indexOf(target)
}
