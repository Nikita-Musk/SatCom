/** Подсказка диапазона для перебора: от половины до полутора текущих значений. */
export function suggestRange(key: string, current: number | null): [low: number, high: number] {
  if (key === 'availability_pct') return [95, 99.99]
  if (current === null || !Number.isFinite(current) || current <= 0) return [1, 10]
  const round = (v: number) => Number(v.toPrecision(3))
  return [round(current * 0.5), round(current * 1.5)]
}
