import { describe, expect, it } from 'vitest'
import { BACKOFF_SOURCE, budgetToCsv, buildReport, describeAssumption, describeSolution, formatReportCell, isCappedByTransponder, transponderFitProblems } from './budgetReport'
import response from './fixtures/budget-response.json'
import solutionFixture from './fixtures/budget-solution.json'
import type { BudgetResponse, Solution } from './budgetTypes'

const r = response as BudgetResponse

describe('buildReport', () => {
  const sections = buildReport(r)
  const section = (title: string) => sections.find((s) => s.title === title)!
  const row = (title: string, label: string) => section(title).rows.find((x) => x.label === label)!

  it('has the sections of the SatMaster report in order', () => {
    expect(sections.map((s) => s.title)).toEqual([
      'Вычисленные исходные данные',
      'Соседние спутники (интерференция по диаграммам направленности)',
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
    expect(labels).toContain(`Транспондер: input back-off total (${BACKOFF_SOURCE.spare_power})`)
    expect(labels).toContain(`HPA станции: output back-off (${BACKOFF_SOURCE.typical})`)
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
    expect(Object.keys(BACKOFF_SOURCE).sort()).toEqual(['balanced', 'curve', 'input', 'modcod', 'power_limited', 'spare_power', 'typical'])
  })
})

describe('describeSolution', () => {
  const found = solutionFixture as BudgetResponse
  const solution = (change: Partial<Solution>): Solution => ({ ...(found.solution as Solution), ...change })

  it('reads the real solved antenna diameter', () => {
    const text = describeSolution(found.solution as Solution, found)
    expect(text.ok).toBe(true)
    expect(text.title).toBe('Минимальный диаметр антенны uplink')
    expect(text.detail).toContain('1,113 м')
    expect(text.detail).toContain('мощность HPA 40 Вт')
  })

  it('has a title and a number for every task', () => {
    const cases: [Solution['target'], string, string][] = [
      ['uplink_power', 'Вт', 'Минимальная мощность BUC / HPA'],
      ['downlink_antenna_diameter', 'м', 'Минимальный диаметр антенны downlink'],
      ['information_rate', 'Мбит/с', 'Максимальная информационная скорость'],
      ['availability', '%', 'Максимальная общая доступность'],
    ]
    for (const [target, unit, title] of cases) {
      const text = describeSolution(solution({ target, unit, value: 12.5 }), found)
      expect(text.title).toBe(title)
      expect(text.detail).toContain(unit)
      expect(text.ok).toBe(true)
    }
  })

  it('mentions the symbol rate and bandwidth for a found rate', () => {
    const text = describeSolution(solution({ target: 'information_rate', unit: 'Мбит/с', value: 20 }), found)
    expect(text.detail).toContain('Мбод')
    expect(text.detail).toContain('МГц')
  })

  it('mentions both availabilities for a found availability', () => {
    const text = describeSolution(solution({ target: 'availability', unit: '%', value: 99.7 }), found)
    expect(text.detail).toContain('uplink')
    expect(text.detail).toContain('downlink')
  })

  it('explains a limit reached by the search range', () => {
    const smallest = describeSolution(solution({ status: 'at_limit', value: 0.3 }), found)
    expect(smallest.ok).toBe(true)
    expect(smallest.detail).toContain('самой маленькой антенны')
    expect(smallest.detail).toContain('0,3 м')
    const transponder = describeSolution(solution({ target: 'information_rate', unit: 'Мбит/с', status: 'at_limit', range_high: 44.6, value: 44.6 }), found)
    expect(transponder.detail).toContain('ограничена транспондером')
    const ceiling = describeSolution(solution({ target: 'availability', unit: '%', status: 'at_limit', range_high: 99.99, value: 99.99 }), found)
    expect(ceiling.detail).toContain('99,99 %')
  })

  it('says that the requirement is not reachable, naming the end of the range', () => {
    const dish = describeSolution(solution({ status: 'not_reachable', value: 25, margin_db: -3.2 }), found)
    expect(dish.ok).toBe(false)
    expect(dish.detail).toContain('Не достижимо')
    expect(dish.detail).toContain('25 м')
    expect(dish.detail).toContain('-3,2')
    const rate = describeSolution(solution({ target: 'information_rate', unit: 'Мбит/с', status: 'not_reachable', value: 0.001, range_low: 0.001, margin_db: -1 }), found)
    expect(rate.detail).toContain('минимальная скорость')
    expect(rate.detail).toContain('0,001 Мбит/с')
  })
})


describe('neighbours and cross-polar reuse in the report', () => {
  const sections = buildReport(r)
  const neighbours = sections.find((s) => s.title.startsWith('Соседние спутники'))!

  it('lists angle, discrimination, overlap and density for every leg of the neighbour', () => {
    expect(neighbours.columns).toEqual(['Uplink', 'Downlink'])
    expect(neighbours.rows).toHaveLength(4)
    const density = neighbours.rows.find((x) => x.label.endsWith('Csat/ASIo'))!
    expect(density.label).toContain('NEIGHBOUR-A')
    expect(density.values).toEqual([r.adjacent_satellites[0].uplink.csat_over_asio_dbhz, r.adjacent_satellites[0].downlink.csat_over_asio_dbhz])
    expect(neighbours.rows[0].values).toEqual([r.adjacent_satellites[0].uplink.separation_deg, r.adjacent_satellites[0].downlink.separation_deg])
  })

  it('has no neighbour section when there are no neighbours', () => {
    const without = buildReport({ ...r, adjacent_satellites: [] })
    expect(without.some((s) => s.title.startsWith('Соседние спутники'))).toBe(false)
  })

  it('shows the cross-polar C/XPI of every leg and of the total', () => {
    for (const title of ['Uplink Calculation', 'Downlink Calculation', 'Totals per Carrier (End-to-End)']) {
      const row = sections.find((s) => s.title === title)!.rows.find((x) => x.label.startsWith('C/XPI'))!
      expect(row.values.every((v) => typeof v === 'number'), title).toBe(true)
    }
    const up = sections.find((s) => s.title === 'Uplink Calculation')!.rows.find((x) => x.label.startsWith('C/XPI'))!
    expect((up.values[1] as number) < (up.values[0] as number)).toBe(true) // дождь на uplink ухудшает развязку
  })

  it('names the automatic choices made for neighbours and reuse', () => {
    const find = (key: string) => describeAssumption(r.assumptions.find((a) => a.key === key)!)
    expect(find('antenna_pattern').label).toContain('Диаграмма направленности')
    expect(find('antenna_pattern').value).toBe('ITU-R S.580-6')
    expect(find('adjacent_satellites[0].power_offset_db').label).toBe('Сосед 1: превышение мощности над нашей несущей')
    expect(find('frequency_reuse.station_xpd_db').label).toContain('Повторное использование частот')
    expect(find('frequency_reuse.station_xpd_db').value).toContain('30')
  })
})

describe('carriers in the transponder in the AUTO list', () => {
  it('names the choice made from the carrier band', () => {
    const row = describeAssumption({ key: 'transponder.carriers', value: 'несколько (несущая уже транспондера)', unit: '', source: 'computed' })
    expect(row.label).toBe('Транспондер: Несущих в транспондере (по занятой полосе)')
    expect(row.value).toContain('несколько')
  })

  it('names the band chosen by the frequency, not by its raw key', () => {
    expect(describeAssumption({ key: 'band', value: 'Ku (по частоте)', unit: '', source: 'computed' }).label).toBe('Диапазон (по частоте)')
  })

  it('names the loading plan and the EIRP that follows from it', () => {
    expect(describeAssumption({ key: 'transponder.load_plan', value: '4 равных несущих', unit: '', source: 'computed' }).label).toBe('Транспондер: План загрузки транспондера')
    expect(describeAssumption({ key: 'uplink.eirp_dbw', value: 71.4, unit: 'дБВт', source: 'computed' }).label).toBe('Uplink: EIRP несущей (по плану загрузки)')
  })

  it('names the typical multi-carrier back-off', () => {
    const row = describeAssumption({ key: 'transponder.obo_total_db', value: 3.5, unit: 'дБ', source: 'typical' })
    expect(row.label).toBe('Транспондер: Output back-off total')
    expect(row.value).toBe('3,5 дБ')
  })
})

describe('a carrier that does not fit into the transponder', () => {
  const base = response as BudgetResponse
  const withSegment = (change: Partial<BudgetResponse['space_segment']>, mode: BudgetResponse['mode'] = 'sized'): BudgetResponse => ({
    ...base,
    mode,
    link_works: false,
    space_segment: { ...base.space_segment, fits_transponder: false, ...change },
  })

  it('has no problems when the carrier fits', () => {
    expect(base.space_segment.fits_transponder).toBe(true)
    expect(transponderFitProblems(base)).toEqual([])
  })

  it('names the bandwidth of the carrier and of the transponder', () => {
    // 60 МГц в транспондере 36 МГц: занято 166,7 %
    const [problem, ...others] = transponderFitProblems(withSegment({ allocated_bandwidth_mhz: 60, bandwidth_used_pct: 166.67, power_used_pct: 100 }))
    expect(others).toEqual([])
    expect(problem).toContain('60,00 МГц')
    expect(problem).toContain('166,7 %')
    expect(problem).toContain('36,0 МГц')
    expect(problem).toContain('не помещается')
  })

  it('names the power equivalent bandwidth when the transponder has not enough power', () => {
    const [problem, ...others] = transponderFitProblems(
      withSegment({ allocated_bandwidth_mhz: 18, bandwidth_used_pct: 50, power_used_pct: 111.1, power_equivalent_bandwidth_mhz: 40 }),
    )
    expect(others).toEqual([])
    expect(problem).toContain('PEB 40,00 МГц')
    expect(problem).toContain('больше полосы транспондера 36,0 МГц')
    expect(problem).toContain('приёмную антенну')
  })

  it('advises another remedy when the power was given', () => {
    const [problem] = transponderFitProblems(
      withSegment({ allocated_bandwidth_mhz: 18, bandwidth_used_pct: 50, power_used_pct: 134, power_equivalent_bandwidth_mhz: 48.3 }, 'hpa_power'),
    )
    expect(problem).toContain('Уменьшите EIRP uplink')
  })

  it('says that the sizing stopped at the power the transponder can give', () => {
    const capped = withSegment({ allocated_bandwidth_mhz: 18, bandwidth_used_pct: 50, power_used_pct: 100, fits_transponder: true })
    expect(isCappedByTransponder(capped)).toBe(true)
    const [problem, ...others] = transponderFitProblems(capped)
    expect(others).toEqual([])
    expect(problem).toContain('100 % мощности транспондера')
    expect(problem).toContain('запас всё равно отрицателен')
    // с работающей связью или с заданной мощностью это не предел подбора
    expect(isCappedByTransponder({ ...capped, link_works: true })).toBe(false)
    expect(isCappedByTransponder({ ...capped, mode: 'hpa_power' })).toBe(false)
  })

  it('lists both problems', () => {
    const problems = transponderFitProblems(withSegment({ allocated_bandwidth_mhz: 54, bandwidth_used_pct: 150, power_used_pct: 140, power_equivalent_bandwidth_mhz: 50.4 }))
    expect(problems).toHaveLength(2)
  })
})
