import { describe, expect, it } from 'vitest'
import { toCsv } from './exportCsv'

describe('toCsv', () => {
  it('uses semicolons, decimal commas, a BOM and CRLF', () => {
    const csv = toCsv(['a', 'b'], [['x', 1.5], ['y', null]])
    expect(csv).toBe('\uFEFFa;b\r\nx;1,5\r\ny;\r\n')
  })

  it('quotes cells that contain separators, quotes or line breaks', () => {
    const csv = toCsv(['h'], [['a;b'], ['say "hi"'], ['two\nlines']])
    expect(csv).toContain('"a;b"')
    expect(csv).toContain('"say ""hi"""')
    expect(csv).toContain('"two\nlines"')
  })

  it('writes an empty cell for null', () => {
    expect(toCsv(['a', 'b'], [[null, 'x']])).toContain('\r\n;x\r\n')
  })
})
