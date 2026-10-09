import { niceTicks } from './chartTicks'

export interface ChartPoint {
  x: number
  y: number
}

export interface ChartSeries {
  name: string
  points: ChartPoint[]
  color: string
}

interface ChartProps {
  series: ChartSeries[]
  xLabel: string
  yLabel: string
  /** Горизонтальная линия, например 0 дБ запаса. */
  referenceY?: number
}

const WIDTH = 640
const HEIGHT = 320
const MARGIN = { top: 16, right: 20, bottom: 44, left: 56 }

const format = (value: number) => Number(value.toPrecision(4)).toLocaleString('ru-RU')

/** Простой линейный график на SVG (без внешних библиотек). */
export function Chart({ series, xLabel, yLabel, referenceY }: ChartProps) {
  const all = series.flatMap((s) => s.points)
  if (all.length === 0) return <p className="hint">Нет точек для графика.</p>

  const xs = all.map((p) => p.x)
  const ys = [...all.map((p) => p.y), ...(referenceY === undefined ? [] : [referenceY])]
  const xMin = Math.min(...xs)
  const xMax = Math.max(...xs)
  let yMin = Math.min(...ys)
  let yMax = Math.max(...ys)
  const pad = (yMax - yMin || 1) * 0.08
  yMin -= pad
  yMax += pad

  const innerW = WIDTH - MARGIN.left - MARGIN.right
  const innerH = HEIGHT - MARGIN.top - MARGIN.bottom
  const sx = (x: number) => MARGIN.left + (xMax === xMin ? innerW / 2 : ((x - xMin) / (xMax - xMin)) * innerW)
  const sy = (y: number) => MARGIN.top + innerH - ((y - yMin) / (yMax - yMin)) * innerH

  const xTicks = niceTicks(xMin, xMax)
  const yTicks = niceTicks(yMin, yMax)

  return (
    <figure className="chart">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`${yLabel} от ${xLabel}`}>
        {yTicks.map((t) => (
          <g key={`y${t}`}>
            <line x1={MARGIN.left} x2={WIDTH - MARGIN.right} y1={sy(t)} y2={sy(t)} className="grid-line" />
            <text x={MARGIN.left - 8} y={sy(t) + 4} textAnchor="end" className="tick">
              {format(t)}
            </text>
          </g>
        ))}
        {xTicks.map((t) => (
          <text key={`x${t}`} x={sx(t)} y={HEIGHT - MARGIN.bottom + 18} textAnchor="middle" className="tick">
            {format(t)}
          </text>
        ))}
        {referenceY !== undefined && (
          <line x1={MARGIN.left} x2={WIDTH - MARGIN.right} y1={sy(referenceY)} y2={sy(referenceY)} className="reference-line" />
        )}
        <line x1={MARGIN.left} x2={MARGIN.left} y1={MARGIN.top} y2={HEIGHT - MARGIN.bottom} className="axis" />
        <line x1={MARGIN.left} x2={WIDTH - MARGIN.right} y1={HEIGHT - MARGIN.bottom} y2={HEIGHT - MARGIN.bottom} className="axis" />
        {series.map((s) => (
          <g key={s.name}>
            <polyline
              fill="none"
              stroke={s.color}
              strokeWidth={2}
              points={s.points.map((p) => `${sx(p.x)},${sy(p.y)}`).join(' ')}
            />
            {s.points.map((p) => (
              <circle key={p.x} cx={sx(p.x)} cy={sy(p.y)} r={3} fill={s.color}>
                <title>{`${s.name}: ${format(p.y)} при ${format(p.x)}`}</title>
              </circle>
            ))}
          </g>
        ))}
        <text x={MARGIN.left + innerW / 2} y={HEIGHT - 6} textAnchor="middle" className="axis-label">
          {xLabel}
        </text>
        <text transform={`translate(14 ${MARGIN.top + innerH / 2}) rotate(-90)`} textAnchor="middle" className="axis-label">
          {yLabel}
        </text>
      </svg>
      <figcaption className="legend">
        {series.map((s) => (
          <span key={s.name}>
            <i style={{ background: s.color }} /> {s.name}
          </span>
        ))}
      </figcaption>
    </figure>
  )
}
