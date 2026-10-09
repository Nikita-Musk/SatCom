import { describe, expect, it } from 'vitest'
import { resultRows, resultToCsv, toCsv } from './exportCsv'
import response from './fixtures/response.json'
import type { LinkBudgetResponse } from './types'

const result = response as LinkBudgetResponse

describe('toCsv', () => {
  it('uses semicolons, decimal commas, a BOM and CRLF', () => {
    const csv = toCsv(['a', 'b'], [['x', 1.5], ['y', null]])
    expect(csv).toBe('﻿a;b\r\nx;1,5\r\ny;\r\n')
  })

  it('quotes cells that contain separators, quotes or line breaks', () => {
    const csv = toCsv(['h'], [['a;b'], ['say "hi"'], ['two\nlines']])
    expect(csv).toContain('"a;b"')
    expect(csv).toContain('"say ""hi"""')
    expect(csv).toContain('"two\nlines"')
  })
})

describe('resultRows', () => {
  it('covers geometry, both legs, noise contributions and the summary', () => {
    const sections = new Set(resultRows(result).map((r) => r[0]))
    expect([...sections]).toEqual(['Геометрия', 'Uplink', 'Downlink', 'Состав шума', 'Итог'])
  })

  it('contains the key numbers of the response', () => {
    const rows = resultRows(result)
    const find = (parameter: string) => rows.find((r) => r[1] === parameter)?.[2]
    expect(find('EIRP станции')).toBe(result.uplink.transmit.eirp_dbw)
    expect(find('Запас по линии')).toBe(result.performance.link_margin_db)
    expect(find('Информационная скорость')).toBe(result.performance.bit_rate_mbps)
  })

  it('marks out-of-band interferers', () => {
    const rows = resultRows(result)
    expect(rows.find((r) => r[1] === 'Вне полосы')?.[2]).toBe('вне полосы')
  })

  it('includes the amplifier rows only when an amplifier is used', () => {
    expect(resultRows(result).some((r) => r[1] === 'IBO')).toBe(true)
    const plain = { ...result, uplink: { ...result.uplink, transmit: { ...result.uplink.transmit, amplifier: null } } }
    expect(resultRows(plain).some((r) => r[1] === 'IBO')).toBe(false)
  })
})

describe('resultToCsv', () => {
  it('has a header and one line per row', () => {
    const csv = resultToCsv(result)
    expect(csv.split('\r\n')[0]).toBe('﻿Раздел;Параметр;Значение;Единица')
    expect(csv.trim().split('\r\n').length).toBe(resultRows(result).length + 1)
  })
})
