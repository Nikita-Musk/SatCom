export type Axis = 'lat' | 'lon'

export type ParseResult = { ok: true; value: number } | { ok: false; error: string }

// Латинские и русские обозначения полушарий
const HEMISPHERE: Record<string, { axis: Axis; sign: 1 | -1 }> = {
  N: { axis: 'lat', sign: 1 },
  S: { axis: 'lat', sign: -1 },
  E: { axis: 'lon', sign: 1 },
  W: { axis: 'lon', sign: -1 },
  С: { axis: 'lat', sign: 1 },
  Ю: { axis: 'lat', sign: -1 },
  В: { axis: 'lon', sign: 1 },
  З: { axis: 'lon', sign: -1 },
}

const LIMIT: Record<Axis, number> = { lat: 90, lon: 180 }
const LETTERS: Record<Axis, string> = { lat: 'N или S (С или Ю)', lon: 'E или W (В или З)' }

// [буква]? градусы [°]? [минуты ']? [секунды "]? [буква]?
const PATTERN =
  /^([NSEWСЮВЗ])?\s*(-?\d+(?:[.,]\d+)?)\s*°?\s*(?:(\d+(?:[.,]\d+)?)\s*['′]\s*)?(?:(\d+(?:[.,]\d+)?)\s*["″]\s*)?([NSEWСЮВЗ])?$/

function toNumber(text: string): number {
  return Number(text.replace(',', '.'))
}

/**
 * Разбирает координату: "60W", "32N", "32.5 N", "N 32.5", "55°45'N", "-60" (со знаком).
 * Возвращает значение в градусах со знаком (S и W — отрицательные).
 */
export function parseCoordinate(input: string, axis: Axis): ParseResult {
  const text = input.trim().toUpperCase()
  if (text === '') return { ok: false, error: 'Введите значение' }

  const match = PATTERN.exec(text)
  if (!match) {
    return { ok: false, error: `Формат: число и буква ${LETTERS[axis]}, например ${axis === 'lat' ? '55.75N' : '37.62E'}` }
  }
  const [, prefix, deg, min, sec, suffix] = match
  if (prefix && suffix) return { ok: false, error: 'Буква полушария указана дважды' }

  const letter = prefix ?? suffix
  let sign = 1
  if (letter) {
    const hemisphere = HEMISPHERE[letter]
    if (hemisphere.axis !== axis) {
      return { ok: false, error: `Здесь нужна буква ${LETTERS[axis]}` }
    }
    if (deg.startsWith('-')) {
      return { ok: false, error: 'Укажите либо знак «−», либо букву полушария' }
    }
    sign = hemisphere.sign
  }

  const degrees = toNumber(deg)
  const minutes = min ? toNumber(min) : 0
  const seconds = sec ? toNumber(sec) : 0
  if (minutes >= 60 || seconds >= 60) return { ok: false, error: 'Минуты и секунды должны быть меньше 60' }

  const magnitude = Math.abs(degrees) + minutes / 60 + seconds / 3600
  const value = (degrees < 0 ? -1 : 1) * sign * magnitude
  if (Math.abs(value) > LIMIT[axis]) {
    return { ok: false, error: `Значение должно быть в пределах ±${LIMIT[axis]}°` }
  }
  return { ok: true, value }
}

/** Человекочитаемая запись: 55.75 → "55.75° с. ш.", -60 → "60° з. д." */
export function describeCoordinate(value: number, axis: Axis): string {
  const names =
    axis === 'lat' ? (value >= 0 ? 'с. ш.' : 'ю. ш.') : value >= 0 ? 'в. д.' : 'з. д.'
  return `${Number(Math.abs(value).toFixed(4))}° ${names}`
}

/** Запись для поля ввода: 55.75 → "55.75N", -60 → "60W". Обратна parseCoordinate. */
export function formatCoordinate(value: number, axis: Axis): string {
  const letter = axis === 'lat' ? (value >= 0 ? 'N' : 'S') : value >= 0 ? 'E' : 'W'
  return `${Number(Math.abs(value).toFixed(6))}${letter}`
}
