/**
 * Поиск города: сравнение названий так же, как на сервере (app/domain/catalog.normalize_name) — без регистра,
 * диакритики, апострофов, пробелов и дефисов, ё = е; и подсветка найденного куска в исходном написании.
 */

const LETTER_OR_DIGIT = /[\p{L}\p{N}]/u

/** Один символ названия в том виде, в каком его сравнивает поиск (может дать несколько букв или ни одной). */
function normalizeChar(char: string): string {
  return [...char.toLowerCase().replace('ё', 'е').normalize('NFKD')].filter((c) => LETTER_OR_DIGIT.test(c)).join('')
}

export function normalizeName(text: string): string {
  return [...text].map(normalizeChar).join('')
}

/**
 * Где в названии стоит запрос: [начало, конец) в исходной строке, с апострофами и диакритикой внутри;
 * null — запрос в этом названии не встречается.
 */
export function matchRange(name: string, query: string): [number, number] | null {
  const needle = normalizeName(query)
  if (needle === '') return null
  const chars = [...name]
  const origins: number[] = []
  let normalized = ''
  let offset = 0
  for (const char of chars) {
    const n = normalizeChar(char)
    for (let k = 0; k < n.length; k++) origins.push(offset)
    normalized += n
    offset += char.length
  }
  const at = normalized.indexOf(needle)
  if (at < 0) return null
  const lastOrigin = origins[at + needle.length - 1]
  const lastChar = name.codePointAt(lastOrigin) ?? 0
  return [origins[at], lastOrigin + (lastChar > 0xffff ? 2 : 1)]
}

/** «Moscow, US» → ["Moscow", " US"]: после последней запятой страна (как на сервере, domain.catalog.split_city_country). */
export function splitCityCountry(query: string): [string, string | null] {
  const comma = query.lastIndexOf(',')
  if (comma < 0 || normalizeName(query.slice(0, comma)) === '') return [query, null]
  return [query.slice(0, comma), query.slice(comma + 1)]
}

/** Население коротко: 12,6 млн · 250 тыс. · 9 800. */
export function formatPopulation(population: number): string {
  if (population >= 1_000_000) return `${(population / 1_000_000).toLocaleString('ru-RU', { maximumFractionDigits: 1 })} млн`
  if (population >= 10_000) return `${Math.round(population / 1000).toLocaleString('ru-RU')} тыс.`
  return population.toLocaleString('ru-RU')
}
