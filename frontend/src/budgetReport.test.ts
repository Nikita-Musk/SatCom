import { describe, expect, it } from 'vitest'
import { BACKOFF_SOURCE, budgetToCsv, buildReport, formatReportCell } from './budgetReport'
import response from './fixtures/budget-response.json'
import type { BudgetResponse } from './budgetTypes'

const r = response as BudgetResponse

describe('buildReport', () => {
  const sections = buildReport(r)
  const section = (title: string) => sections.find((s) => s.title === title)!
  const row = (title: string, label: string) => section(title).rows.find((x) => x.label === label)!

  it('has the sections of the SatMaster report in order', () => {
    expect(sections.map((s) => s.title)).toEqual([
      'Вычисленные исходные данные',
      'Calculations at Saturation',
      'General Calculations',
      'Uplink Calculation',
      'Downlink Calculation',
      'Totals per Carrier (End-to-End)',
      'EIRP Density Calculations',
      'Earth Station Power Requirements',
      'Space Segment Utilization',
    ])
  })

  it('uses the three weather cases as columns', () => {
    for (const title of ['Uplink Calculation', 'Downlink Calculation', 'Totals per Carrier (End-to-End)', 'EIRP Density Calculations']) {
      expect(section(title).columns).toEqual(['Clear', 'Rain Up', 'Rain Dn'])
    }
    expect(section('General Calculations').columns).toEqual(['Up', 'Down'])
  })

  it('every row has as many values as its table has columns', () => {
    for (const s of sections) {
      for (const x of s.rows) expect(x.values.length, `${s.title}: ${x.label}`).toBe(s.columns.length)
    }
  })

  it('takes values from the response, in the right columns', () => {
    const eirp = row('Uplink Calculation', 'Transmit EIRP').values
    expect(eirp).toEqual(r.cases.map((c) => c.uplink.eirp_dbw))
    expect(row('Downlink Calculation', 'Satellite EIRP per carrier').values[1]).toBe(r.cases[1].downlink.eirp_per_carrier_dbw)
    expect(row('Totals per Carrier (End-to-End)', 'Excess margin').values).toEqual(r.cases.map((c) => c.end_to_end.excess_margin_db))
    expect(row('General Calculations', 'Elevation').values).toEqual([r.uplink_general.elevation_deg, r.downlink_general.elevation_deg])
    expect(row('Earth Station Power Requirements', 'Required HPA power').values).toEqual([r.station_power.hpa_power_w])
    expect(row('Space Segment Utilization', 'Limited by').values).toEqual([r.space_segment.limited_by])
  })

  it('marks only the excess margin row for colouring', () => {
    const marked = sections.flatMap((s) => s.rows.filter((x) => x.margin).map((x) => x.label))
    expect(marked).toEqual(['Excess margin'])
  })

  it('formats numbers with the requested number of decimals', () => {
    expect(formatReportCell({ label: 'a', unit: '', values: [], digits: 4 }, 1.5)).toBe('1,5000')
    expect(formatReportCell({ label: 'a', unit: '', values: [] }, 1.5)).toBe('1,50')
    expect(formatReportCell({ label: 'a', unit: '', values: [] }, null)).toBe('—')
    expect(formatReportCell({ label: 'a', unit: '', values: [] }, 'Power')).toBe('Power')
  })
})

describe('budgetToCsv', () => {
  const csv = budgetToCsv(r)
  const lines = csv.split('\r\n')

  it('starts with the BOM and a header', () => {
    expect(lines[0]).toBe('﻿Раздел;Параметр;Значение 1;Значение 2;Значение 3;Единица')
  })

  it('contains every section title and every row', () => {
    const sections = buildReport(r)
    for (const s of sections) expect(csv).toContain(s.title)
    const rows = sections.reduce((n, s) => n + s.rows.length + 2, 0)
    expect(lines.filter((l) => l !== '').length).toBe(rows + 1)
  })

  it('writes decimal commas and fixed column counts', () => {
    expect(csv).toMatch(/Transmit EIRP;[\d,-]+;[\d,-]+;[\d,-]+;дБВт/)
    for (const line of lines.slice(1).filter((l) => l !== '')) expect(line.split(';').length).toBe(6)
  })
})

describe('automatic back-off in the report', () => {
  const sections = buildReport(r)
  const derived = sections.find((s) => s.title === 'Вычисленные исходные данные')!

  it('shows where each back-off comes from', () => {
    const labels = derived.rows.map((x) => x.label)
    expect(labels).toContain(`Транспондер: input back-off total (${BACKOFF_SOURCE.modcod})`)
    expect(labels).toContain(`HPA станции: output back-off (${BACKOFF_SOURCE.modcod})`)
  })

  it('reports the back-off values the program chose', () => {
    const value = (start: string) => derived.rows.find((x) => x.label.startsWith(start))!.values[0]
    expect(value('Транспондер: input')).toBe(r.derived.transponder_ibo_db)
    expect(value('Транспондер: output')).toBe(r.derived.transponder_obo_db)
    expect(value('HPA станции: output')).toBe(r.derived.hpa_obo_db)
  })

  it('shows no intermodulation as a dash on the downlink', () => {
    const row = sections.find((s) => s.title === 'Downlink Calculation')!.rows.find((x) => x.label === 'C/IM')!
    expect(row.values).toEqual([null, null, null])
    expect(formatReportCell(row, null)).toBe('—')
  })

  it('has the rain XPD for both legs', () => {
    const row = sections.find((s) => s.title === 'General Calculations')!.rows.find((x) => x.label.startsWith('XPD during rain'))!
    expect(row.values).toEqual([r.uplink_general.xpd_rain_db, r.downlink_general.xpd_rain_db])
  })

  it('has readable names for every source', () => {
    expect(Object.keys(BACKOFF_SOURCE).sort()).toEqual(['curve', 'input', 'modcod'])
  })
})
