import { describe, expect, it } from 'vitest'
import type { ComparisonRow, SatmasterCompareResult } from './budgetTypes'
import fixture from './fixtures/satmaster-compare.json'
import { formatDifference, formatValue, groupBySection, onlyDifferences, rowStatus, verdictOf } from './satmasterRows'

const row = (patch: Partial<ComparisonRow>): ComparisonRow => ({
  section: 'Uplink Calculation',
  label: 'Transmit EIRP',
  column: 'Clear',
  reported: 70.92,
  ours: 70.93,
  difference: 0.01,
  tolerance: 0.1,
  ok: true,
  known: '',
  ...patch,
})

describe('rows of the comparison', () => {
  it('groups the rows by the table of the report keeping the order', () => {
    const groups = groupBySection([row({}), row({ label: 'C/No (thermal)' }), row({ section: 'Totals', label: 'Excess margin' })])
    expect(groups.map((g) => [g.section, g.rows.length])).toEqual([
      ['Uplink Calculation', 2],
      ['Totals', 1],
    ])
  })

  it('tells a good row, a known difference and a failure apart', () => {
    expect(rowStatus(row({}))).toBe('ok')
    expect(rowStatus(row({ ok: false, known: 'other formula' }))).toBe('known')
    expect(rowStatus(row({ ok: false }))).toBe('bad')
  })

  it('keeps only the rows outside the tolerance', () => {
    expect(onlyDifferences([row({}), row({ ok: false }), row({ ok: false, known: 'x' })])).toHaveLength(2)
  })

  it('shows differences with a sign and a missing value as a dash', () => {
    expect(formatDifference(row({ difference: 0.123 }))).toBe('+0,12')
    expect(formatDifference(row({ difference: -0.5 }))).toBe('−0,50')
    expect(formatDifference(row({ difference: 0.001 }))).toBe('0,00')
    expect(formatDifference(row({ difference: null }))).toBe('—')
    expect(formatValue(null, 'Transmit EIRP')).toBe('—')
  })

  it('prints powers and bandwidths with four decimals like SatMaster, the rest with two', () => {
    expect(formatValue(282.3078, 'Required HPA power')).toBe('282,3078')
    expect(formatValue(6.0588, 'Occupied bandwidth')).toBe('6,0588')
    expect(formatValue(70.924, 'Transmit EIRP')).toBe('70,92')
  })
})

describe('verdict', () => {
  const result = fixture as unknown as SatmasterCompareResult

  it('counts the failures and keeps the known differences apart', () => {
    const verdict = verdictOf(result)
    expect(verdict.tone).toBe('bad')
    expect(verdict.text).toContain('1 из')
  })

  it('is green when only known differences remain', () => {
    const verdict = verdictOf({ ...result, mismatches: 0, known_differences: 2 })
    expect(verdict.tone).toBe('ok')
    expect(verdict.text).toContain('2 — известное расхождение')
  })

  it('is green when everything agrees', () => {
    const verdict = verdictOf({ ...result, mismatches: 0, known_differences: 0 })
    expect(verdict).toEqual({ tone: 'ok', text: `Все ${result.rows.length} из ${result.rows.length} строк совпали с отчётом SatMaster` })
  })
})
