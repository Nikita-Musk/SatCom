import { useEffect, useState } from 'react'
import { fetchSweepParameters, runModCodTable, runSweep } from './api'
import type { AnalysisMetrics, BudgetRequest, ModCodTable, SweepParameterInfo, SweepResult } from './budgetTypes'
import { Chart } from './Chart'
import { suggestRange } from './ranges'
import { Tabs } from './Tabs'

const ANALYSIS_TABS = ['Перебор параметра', 'Сравнение ModCod'] as const
type AnalysisTab = (typeof ANALYSIS_TABS)[number]

interface AnalysisProps {
  /** Запрос из текущих полей формы; бросает Error с понятным текстом, если поле заполнено неверно. */
  buildRequest: () => BudgetRequest
}

const fmt = (value: number | null | undefined, digits = 2) =>
  value === null || value === undefined ? '—' : value.toLocaleString('ru-RU', { maximumFractionDigits: digits })

const MODE_NOTE: Record<string, string> = {
  sized:
    'EIRP и мощность HPA здесь не входные данные, а результат: для каждой точки они подбираются заново под нулевой запас, поэтому запас всегда около 0, а EIRP меняется. ' +
    'Он меняется и тогда, когда перебирается параметр спутника (например, SFD): SFD задаёт усиление транспондера, а значит, какую долю мощности транспондера получает несущая при том же EIRP станции. ' +
    'Чтобы держать EIRP станции неизменным и смотреть на изменение запаса, задайте EIRP или мощность HPA.',
  eirp: 'EIRP uplink задан и не меняется, запас показывает, как перебираемый параметр на него влияет.',
  hpa_power: 'Мощность HPA задана и не меняется, запас показывает, как перебираемый параметр на него влияет.',
}

/** Общая обвязка: загрузка, ошибка, запуск действия с запросом из формы. */
function useAction() {
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  async function run(action: () => Promise<void>) {
    setError(null)
    setLoading(true)
    try {
      await action()
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }
  return { loading, error, run }
}

function useParameters(buildRequest: () => BudgetRequest) {
  const [parameters, setParameters] = useState<SweepParameterInfo[]>([])
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let cancelled = false
    try {
      fetchSweepParameters(buildRequest())
        .then((list) => !cancelled && setParameters(list))
        .catch((e: Error) => !cancelled && setError(e.message))
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    }
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- форма читается один раз при открытии вкладки
  }, [])
  return { parameters, error }
}

function SweepPanel({ buildRequest }: AnalysisProps) {
  const { parameters, error: loadError } = useParameters(buildRequest)
  const [key, setKey] = useState('downlink_antenna_diameter_m')
  const [start, setStart] = useState('')
  const [stop, setStop] = useState('')
  const [steps, setSteps] = useState('11')
  const [view, setView] = useState<'Margin' | 'HPA power' | 'Usage'>('Margin')
  const [result, setResult] = useState<SweepResult | null>(null)
  const { loading, error, run } = useAction()

  const select = (newKey: string) => {
    setKey(newKey)
    const [low, high] = suggestRange(newKey, parameters.find((p) => p.key === newKey)?.current_value ?? null)
    setStart(String(low))
    setStop(String(high))
  }
  useEffect(() => {
    if (parameters.length > 0 && start === '') select(key)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parameters])

  const submit = () =>
    run(async () => {
      const [from, to, count] = [start, stop, steps].map((v) => Number(v.replace(',', '.')))
      if (![from, to, count].every(Number.isFinite)) throw new Error('Начало, конец и число точек должны быть числами')
      setResult(await runSweep(buildRequest(), key, from, to, count))
    })

  const points = result?.points ?? []
  const label = result ? `${result.parameter.label}, ${result.parameter.unit}` : ''
  const line = (name: string, color: string, pick: (m: AnalysisMetrics) => number) => ({
    name,
    color,
    points: points.map((p) => ({ x: p.value, y: pick(p) })),
  })
  const charts = {
    Margin: { y: 'Worst excess margin, dB', series: [line('Excess margin', '#1d4ed8', (m) => m.worst_excess_margin_db)], reference: 0 },
    'HPA power': { y: 'HPA power, W', series: [line('HPA power', '#b45309', (m) => m.hpa_power_w)], reference: undefined },
    Usage: {
      y: 'Transponder usage, %',
      series: [line('BW usage', '#15803d', (m) => m.bandwidth_used_pct), line('PEB usage', '#b91c1c', (m) => m.power_used_pct)],
      reference: 100,
    },
  }[view]

  return (
    <div>
      <div className="row-fields">
        <label className="field">
          <span className="field-label">Параметр</span>
          <select value={key} onChange={(e) => select(e.target.value)}>
            {parameters.map((p) => (
              <option key={p.key} value={p.key}>{p.label}, {p.unit}</option>
            ))}
          </select>
        </label>
        <label className="field"><span className="field-label">От</span><input type="text" value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <label className="field"><span className="field-label">До</span><input type="text" value={stop} onChange={(e) => setStop(e.target.value)} /></label>
        <label className="field"><span className="field-label">Точек</span><input type="text" value={steps} onChange={(e) => setSteps(e.target.value)} /></label>
        <button type="button" onClick={submit} disabled={loading || parameters.length === 0}>
          {loading ? 'Считаю…' : 'Построить'}
        </button>
      </div>
      <p className="hint">
        Каждая точка — полный бюджет с подбором, около секунды; пустое поле параметра в форме (AUTO) тоже можно перебирать.
        BW usage — доля полосы транспондера, занятая несущей; PEB usage — доля мощности транспондера (power-equivalent bandwidth, отнесённая к его полосе).
      </p>
      {(loadError || error) && <pre className="error">{loadError ?? error}</pre>}

      {result && (
        <>
          <p className="hint">{MODE_NOTE[result.mode]}</p>
          {result.failures.map((f) => (
            <p key={f.value} className="hint hint-error">{label} = {fmt(f.value, 4)}: {f.error}</p>
          ))}
          {points.length > 0 && (
            <>
              <Tabs tabs={['Margin', 'HPA power', 'Usage'] as const} active={view} onChange={setView} />
              <Chart xLabel={label} yLabel={charts.y} series={charts.series} referenceY={charts.reference} />
              <table>
                <thead>
                  <tr>
                    <th>{label}</th>
                    <th>Excess margin, dB</th>
                    <th>HPA power, W</th>
                    <th>Uplink EIRP, dBW</th>
                    <th>Es/No (Clear), dB</th>
                    <th>Info rate, Mbit/s</th>
                    <th>BW usage, %</th>
                    <th>PEB usage, %</th>
                    <th>Link</th>
                  </tr>
                </thead>
                <tbody>
                  {points.map((p) => (
                    <tr key={p.value}>
                      <td className="num">{fmt(p.value, 4)}</td>
                      <td className="num">{fmt(p.worst_excess_margin_db)}</td>
                      <td className="num">{fmt(p.hpa_power_w)}</td>
                      <td className="num">{fmt(p.uplink_eirp_dbw)}</td>
                      <td className="num">{fmt(p.clear_c_over_n_db)}</td>
                      <td className="num">{fmt(p.information_rate_mbps)}</td>
                      <td className="num">{fmt(p.bandwidth_used_pct, 1)}</td>
                      <td className="num">{fmt(p.power_used_pct, 1)}</td>
                      <td className={p.link_works ? 'cell-ok' : 'cell-bad'}>{p.link_works ? 'OK' : 'fails'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </>
          )}
        </>
      )}
    </div>
  )
}

function ModCodPanel({ buildRequest }: AnalysisProps) {
  const [target, setTarget] = useState('0')
  const [table, setTable] = useState<ModCodTable | null>(null)
  const { loading, error, run } = useAction()

  const submit = () =>
    run(async () => {
      const margin = Number(target.replace(',', '.'))
      if (!Number.isFinite(margin)) throw new Error('Целевой запас должен быть числом')
      setTable(await runModCodTable(buildRequest(), margin))
    })

  return (
    <div>
      <div className="row-fields">
        <label className="field">
          <span className="field-label">Целевой Excess margin, дБ</span>
          <input type="text" value={target} onChange={(e) => setTarget(e.target.value)} />
        </label>
        <button type="button" onClick={submit} disabled={loading}>
          {loading ? 'Считаю… (все ModCod, до минуты)' : 'Сравнить все ModCod'}
        </button>
      </div>
      <p className="hint">
        Для каждого ModCod считается полный бюджет при тех же скорости и станциях.
        Если мощность не задана — подбирается под нулевой запас, лучшим считается ModCod с наименьшей мощностью HPA в пределах транспондера;
        если задана — лучшим считается самый эффективный из подходящих (самая узкая несущая).
      </p>
      {error && <pre className="error">{error}</pre>}

      {table && (
        <table>
          <thead>
            <tr>
              <th>ModCod</th>
              <th>η, bit/sym</th>
              <th>Required Es/No, dB</th>
              <th>Excess margin, dB</th>
              <th>HPA power, W</th>
              <th>Allocated BW, MHz</th>
              <th>BW usage, %</th>
              <th>PEB usage, %</th>
              <th>Fits</th>
            </tr>
          </thead>
          <tbody>
            {table.rows.map((row, i) => (
              <tr key={`${row.modulation}-${row.fec_rate}`} className={i === table.best_index ? 'best-row' : undefined}>
                <td>{row.modulation} {row.fec_rate}{i === table.best_index ? ' ★' : ''}</td>
                <td className="num">{fmt(row.spectral_efficiency, 4)}</td>
                <td className="num">{fmt(row.required_es_over_no_db)}</td>
                {row.metrics ? (
                  <>
                    <td className="num">{fmt(row.metrics.worst_excess_margin_db)}</td>
                    <td className="num">{fmt(row.metrics.hpa_power_w)}</td>
                    <td className="num">{fmt(row.metrics.allocated_bandwidth_mhz)}</td>
                    <td className="num">{fmt(row.metrics.bandwidth_used_pct, 1)}</td>
                    <td className="num">{fmt(row.metrics.power_used_pct, 1)}</td>
                    <td className={row.is_viable ? 'cell-ok' : 'cell-bad'}>{row.is_viable ? 'yes' : 'no'}</td>
                  </>
                ) : (
                  <td colSpan={6} className="hint hint-error">{row.error}</td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )
}

export function Analysis({ buildRequest }: AnalysisProps) {
  const [tab, setTab] = useState<AnalysisTab>('Перебор параметра')
  return (
    <div>
      <Tabs tabs={ANALYSIS_TABS} active={tab} onChange={setTab} />
      <p className="hint">
        Поиск значения (мощность, диаметр антенны, скорость, доступность) — в «Бюджете линии», поле «Что подобрать».
      </p>
      {tab === 'Перебор параметра' ? <SweepPanel buildRequest={buildRequest} /> : <ModCodPanel buildRequest={buildRequest} />}
    </div>
  )
}
