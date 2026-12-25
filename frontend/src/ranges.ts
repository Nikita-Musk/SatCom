/** Подсказка диапазона для перебора: от половины до полутора текущих значений (для нуля и отрицательных — ±5). */
export function suggestRange(key: string, current: number | null): [low: number, high: number] {
  if (key === 'overall_availability_pct') return [95, 99.99]
  if (current === null || !Number.isFinite(current)) return [1, 10]
  const round = (v: number) => Number(v.toPrecision(3))
  if (current <= 0) return [round(current - 5), round(current + 5)]
  return [round(current * 0.5), round(current * 1.5)]
}
