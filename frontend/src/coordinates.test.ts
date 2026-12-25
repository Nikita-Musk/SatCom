import { describe, expect, it } from 'vitest'
import { describeCoordinate, formatCoordinate, parseCoordinate } from './coordinates'

const value = (input: string, axis: 'lat' | 'lon') => {
  const r = parseCoordinate(input, axis)
  if (!r.ok) throw new Error(r.error)
  return r.value
}

describe('parseCoordinate', () => {
  it('parses hemisphere letters after the number', () => {
    expect(value('60W', 'lon')).toBe(-60)
    expect(value('32N', 'lat')).toBe(32)
    expect(value('32S', 'lat')).toBe(-32)
    expect(value('37.62E', 'lon')).toBe(37.62)
  })

  it('parses letter before the number, spaces, comma and lowercase', () => {
    expect(value('W 60', 'lon')).toBe(-60)
    expect(value('32.5 n', 'lat')).toBe(32.5)
    expect(value('51,5 e', 'lon')).toBe(51.5)
  })

  it('accepts Russian letters', () => {
    expect(value('60З', 'lon')).toBe(-60)
    expect(value('55.75С', 'lat')).toBe(55.75)
    expect(value('10Ю', 'lat')).toBe(-10)
    expect(value('37В', 'lon')).toBe(37)
  })

  it('accepts plain signed numbers', () => {
    expect(value('-60', 'lon')).toBe(-60)
    expect(value('55.75', 'lat')).toBe(55.75)
  })

  it('parses degrees, minutes and seconds', () => {
    expect(value("55°45'N", 'lat')).toBeCloseTo(55.75, 6)
    expect(value('37°37\'12"E', 'lon')).toBeCloseTo(37.62, 6)
  })

  it('rejects a letter of the wrong axis', () => {
    expect(parseCoordinate('60W', 'lat').ok).toBe(false)
    expect(parseCoordinate('32N', 'lon').ok).toBe(false)
  })

  it('rejects out-of-range values', () => {
    expect(parseCoordinate('91N', 'lat').ok).toBe(false)
    expect(parseCoordinate('181E', 'lon').ok).toBe(false)
    expect(parseCoordinate('-91', 'lat').ok).toBe(false)
  })

  it('rejects ambiguous or malformed input', () => {
    expect(parseCoordinate('-60W', 'lon').ok).toBe(false)
    expect(parseCoordinate('N60W', 'lon').ok).toBe(false)
    expect(parseCoordinate('abc', 'lat').ok).toBe(false)
    expect(parseCoordinate('', 'lat').ok).toBe(false)
    expect(parseCoordinate("10°75'N", 'lat').ok).toBe(false)
  })
})

describe('describeCoordinate', () => {
  it('describes both hemispheres', () => {
    expect(describeCoordinate(55.75, 'lat')).toBe('55.75° с. ш.')
    expect(describeCoordinate(-60, 'lon')).toBe('60° з. д.')
  })
})

describe('formatCoordinate', () => {
  it('writes the hemisphere letter', () => {
    expect(formatCoordinate(55.75, 'lat')).toBe('55.75N')
    expect(formatCoordinate(-33.9, 'lat')).toBe('33.9S')
    expect(formatCoordinate(-60, 'lon')).toBe('60W')
    expect(formatCoordinate(37.62, 'lon')).toBe('37.62E')
  })

  it('is the inverse of parseCoordinate', () => {
    for (const [value, axis] of [[55.75, 'lat'], [-33.9, 'lat'], [-60, 'lon'], [179.999, 'lon'], [0, 'lat']] as const) {
      const parsed = parseCoordinate(formatCoordinate(value, axis), axis)
      expect(parsed.ok && parsed.value).toBe(value)
    }
  })
})
