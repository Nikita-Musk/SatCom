import type { BudgetResponse } from './budgetTypes'

export interface Metric {
  label: string
  unit: string
  value: (r: BudgetResponse) => number
  /** Какое значение считать лучшим; null — просто показать. */
  better: 'higher' | 'lower' | null
}

const worstMargin = (r: BudgetResponse) => Math.min(...r.cases.map((c) => c.end_to_end.excess_margin_db))

/** Показатели для сравнения сценариев: всё читается из полного бюджета (того же, что в отчёте). */
export const COMPARISON_METRICS: Metric[] = [
  { label: 'Худший Excess margin', unit: 'дБ', value: worstMargin, better: 'higher' },
  { label: 'Мощность HPA', unit: 'Вт', value: (r) => r.station_power.hpa_power_w, better: 'lower' },
  { label: 'EIRP несущей Uplink', unit: 'дБВт', value: (r) => r.station_power.eirp_per_carrier_dbw, better: 'lower' },
  { label: 'Es/No Clear (C/N)', unit: 'дБ', value: (r) => r.cases[0].end_to_end.c_over_n_db, better: 'higher' },
  { label: 'Информационная скорость', unit: 'Мбит/с', value: (r) => r.space_segment.information_rate_mbps, better: 'higher' },
  { label: 'Занимаемая полоса транспондера', unit: '%', value: (r) => r.space_segment.bandwidth_used_pct, better: 'lower' },
  { label: 'Использованная мощность транспондера', unit: '%', value: (r) => r.space_segment.power_used_pct, better: 'lower' },
  { label: 'Доступность Uplink', unit: '%', value: (r) => r.derived.uplink_availability_pct, better: null },
  { label: 'Доступность Downlink', unit: '%', value: (r) => r.derived.downlink_availability_pct, better: null },
]

/** Индекс лучшего значения; undefined, если сравнивать нечего (одно значение, равенство или показатель без «лучшего»). */
export function bestIndex(values: number[], better: Metric['better']): number | undefined {
  if (better === null || values.length < 2) return undefined
  const target = better === 'higher' ? Math.max(...values) : Math.min(...values)
  if (values.every((v) => Math.abs(v - target) < 1e-9)) return undefined
  return values.findIndex((v) => Math.abs(v - target) < 1e-9)
}
