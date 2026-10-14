import type { ComparisonRow, SatmasterCompareResult, SatmasterWeather } from './budgetTypes'

export const WEATHER_CHOICES: [SatmasterWeather, string][] = [
  ['printed', 'Погода из отчёта'],
  ['itu', 'Погода ITU-R'],
  ['sized', 'Всё считает программа'],
]

export const WEATHER_HINT: Record<SatmasterWeather, string> = {
  printed:
    'В расчёт подставляются затухания, XPD, мощность HPA и доли доступности, напечатанные в отчёте: сравниваются только формулы бюджета, допуск — округление печати. Здесь не должно быть расхождений.',
  itu: 'Погоду считает наша модель ITU-R (карта осадков P.837-6, как у SatMaster) при той же доле доступности по линиям, мощность подбирается (MIN в отчёте). Расхождения — это разница моделей распространения.',
  sized:
    'Как «Погода ITU-R», но и разбиение доступности по линиям подбирает программа: вся программа целиком против SatMaster.',
}

export interface SectionRows {
  section: string
  rows: ComparisonRow[]
}

/** Строки по таблицам отчёта в порядке появления. */
export function groupBySection(rows: ComparisonRow[]): SectionRows[] {
  const groups: SectionRows[] = []
  for (const row of rows) {
    const last = groups[groups.length - 1]
    if (last && last.section === row.section) last.rows.push(row)
    else groups.push({ section: row.section, rows: [row] })
  }
  return groups
}

export type RowStatus = 'ok' | 'known' | 'bad'

export const rowStatus = (row: ComparisonRow): RowStatus => (row.ok ? 'ok' : row.known ? 'known' : 'bad')

/** Только строки с расхождением (известные и неизвестные). */
export const onlyDifferences = (rows: ComparisonRow[]): ComparisonRow[] => rows.filter((row) => !row.ok)

export interface Verdict {
  tone: 'ok' | 'bad'
  text: string
}

export function verdictOf(result: SatmasterCompareResult): Verdict {
  const total = result.rows.length
  const known = result.known_differences
  if (result.mismatches > 0)
    return { tone: 'bad', text: `Расхождения: ${result.mismatches} из ${total} строк вне допуска` }
  const tail = known > 0 ? `, ещё ${known} — известное расхождение` : ''
  return { tone: 'ok', text: `Все ${total - known} из ${total} строк совпали с отчётом SatMaster${tail}` }
}

/** Значение как в отчёте SatMaster: мощность HPA и ширины полос печатаются с четырьмя знаками, остальное с двумя. */
export function formatValue(value: number | null, label: string): string {
  if (value === null) return '—'
  const digits = /HPA power|bandwidth|rate$|Symbol rate|usage$/i.test(label) ? 4 : 2
  return value.toLocaleString('ru-RU', { minimumFractionDigits: digits, maximumFractionDigits: digits })
}

export function formatDifference(row: ComparisonRow): string {
  if (row.difference === null) return '—'
  const text = Math.abs(row.difference).toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  if (row.difference === 0 || Number(text.replace(',', '.')) === 0) return text
  return `${row.difference > 0 ? '+' : '−'}${text}`
}
