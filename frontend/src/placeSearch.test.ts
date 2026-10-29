import { describe, expect, it } from 'vitest'
import { formatPopulation, matchRange, normalizeName, splitCityCountry } from './placeSearch'

describe('names as the city search compares them', () => {
  it('ignores case, diacritics, apostrophes, spaces and hyphens, like the server', () => {
    expect(normalizeName('Al’met’yevsk')).toBe('almetyevsk')
    expect(normalizeName("Almet'yevsk")).toBe('almetyevsk')
    expect(normalizeName('Saint-Petersburg')).toBe(normalizeName('saint petersburg'))
    expect(normalizeName('Cox’s Bāzār')).toBe('coxsbazar')
    expect(normalizeName('Королёв')).toBe('королев')
    expect(normalizeName(' -’ ')).toBe('')
  })

  it('finds where the query stands in the original spelling, apostrophes included', () => {
    expect('Al’met’yevsk'.slice(...matchRange('Al’met’yevsk', 'almet')!)).toBe('Al’met')
    expect('Al’met’yevsk'.slice(...matchRange('Al’met’yevsk', 'metyev')!)).toBe('met’yev')
    expect('Saint Petersburg'.slice(...matchRange('Saint Petersburg', 'tpeter')!)).toBe('t Peter')
    expect('Cox’s Bāzār'.slice(...matchRange('Cox’s Bāzār', 'bazar')!)).toBe('Bāzār')
    expect('Санкт-Петербург'.slice(...matchRange('Санкт-Петербург', 'петер')!)).toBe('Петер')
    expect(matchRange('Moscow', 'kiev')).toBeNull()
    expect(matchRange('Moscow', '')).toBeNull()
  })

  it('takes the country after the last comma, like the server', () => {
    expect(splitCityCountry('Moscow, US')).toEqual(['Moscow', ' US'])
    expect(splitCityCountry('Cox’s Bāzār, Bangladesh')).toEqual(['Cox’s Bāzār', ' Bangladesh'])
    expect(splitCityCountry('Moscow')).toEqual(['Moscow', null])
    expect(splitCityCountry(', US')).toEqual([', US', null])
  })

  it('shows the population briefly', () => {
    expect(formatPopulation(12_600_000)).toBe('12,6 млн')
    expect(formatPopulation(250_400)).toBe('250 тыс.')
    expect(formatPopulation(9800)).toBe('9 800')
  })
})
