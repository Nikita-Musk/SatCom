import { useEffect, useState } from 'react'
import { fetchSweepParameters, runModCodTable, runSolve, runSweep } from './api'
import { Chart } from './Chart'
import { suggestRange } from './ranges'
import { Tabs } from './Tabs'
import type { LinkBudgetRequest, ModCodTable, SolveResult, SweepParameterInfo, SweepResult } from './types'

const ANALYSIS_TABS = ['Перебор параметра', 'Сравнение ModCod', 'Подбор значения'] as const
type AnalysisTab = (typeof ANALYSIS_TABS)[number]

interface AnalysisProps {
  /** Запрос из текущих полей формы; бросает Error с понятным текстом, если поле заполнено неверно. */
  buildRequest: () => LinkBudgetRequest
}

const fmt = (value: number | null, digits = 2) =>
  value === null ? '—' : value.toLocaleString('ru-RU', { maximumFractionDigits: digits })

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

/** Список параметров с текущими значениями из формы. */
function useParameters(buildRequest: () => LinkBudgetRequest) {
  const [parameters, setParameters] = useState<SweepParameterInfo[]>([])
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    let cancelled = false
    fetchSweepParameters(buildRequest())
      .then((list) => !cancelled && setParameters(list))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- форма читается один раз при открытии вкладки
  }, [])
  return { parameters, error }
}

function ParameterSelect({
  parameters,
  value,
  onChange,
}: {
  parameters: SweepParameterInfo[]
  value: string
  onChange: (key: string, info: SweepParameterInfo | undefined) => void
}) {
  return (
    <label className="field">
      <span className="field-label">Параметр</span>
      <select value={value} onChange={(e) => onChange(e.target.value, parameters.find((p) => p.key === e.target.value))}>
        {parameters.map((p) => (
          <option key={p.key} value={p.key}>
            {p.label}, {p.unit}
          </option>
        ))}
      </select>
    </label>
  )
}

function SweepPanel({ buildRequest }: AnalysisProps) {
  const { parameters, error: loadError } = useParameters(buildRequest)
  const [key, setKey] = useState('rx_antenna_diameter_m')
  const [start, setStart] = useState('')
  const [stop, setStop] = useState('')
  const [steps, setSteps] = useState('21')
  const [view, setView] = useState<'Запас' | 'C/N'>('Запас')
  const [result, setResult] = useState<SweepResult | null>(null)
  const { loading, error, run } = useAction()

  const select = (newKey: string, info = parameters.find((p) => p.key === newKey)) => {
    setKey(newKey)
    const [low, high] = suggestRange(newKey, info?.current_value ?? null)
    setStart(String(low))
    setStop(String(high))
  }
  // Подставляем диапазон, как только пришли текущие значения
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

  const valid = result?.points.filter((p) => p.error === null) ?? []
  const failed = result?.points.filter((p) => p.error !== null) ?? []
  const label = result ? `${result.parameter.label}, ${result.parameter.unit}` : ''

  return (
    <div>
      <div className="row-fields">
        <ParameterSelect parameters={parameters} value={key} onChange={select} />
        <label className="field"><span className="field-label">От</span><input type="text" value={start} onChange={(e) => setStart(e.target.value)} /></label>
        <label className="field"><span className="field-label">До</span><input type="text" value={stop} onChange={(e) => setStop(e.target.value)} /></label>
        <label className="field"><span className="field-label">Точек</span><input type="text" value={steps} onChange={(e) => setSteps(e.target.value)} /></label>
        <button type="button" onClick={submit} disabled={loading || parameters.length === 0}>
          {loading ? 'Считаю…' : 'Построить'}
        </button>
      </div>
      {(error ?? loadError) && <pre className="error">{error ?? loadError}</pre>}
      {result && (
        <>
          <Tabs tabs={['Запас', 'C/N'] as const} active={view} onChange={setView} />
          {view === 'Запас' ? (
            <Chart
              xLabel={label}
              yLabel="Запас по линии, дБ"
              referenceY={0}
              series={[{ name: 'Запас', color: 'var(--accent)', points: valid.map((p) => ({ x: p.value, y: p.link_margin_db ?? 0 })) }]}
            />
          ) : (
            <Chart
              xLabel={label}
              yLabel="C/N, дБ"
              series={[
                { name: 'Uplink', color: 'var(--series-up)', points: valid.map((p) => ({ x: p.value, y: p.cn_uplink_db ?? 0 })) },
                { name: 'Downlink', color: 'var(--series-down)', points: valid.map((p) => ({ x: p.value, y: p.cn_downlink_db ?? 0 })) },
                { name: 'Суммарный', color: 'var(--accent)', points: valid.map((p) => ({ x: p.value, y: p.cn_db ?? 0 })) },
              ]}
            />
          )}
          {failed.length > 0 && (
            <p className="hint">
              Не посчитано точек: {failed.length} из {result.points.length}. Первая причина: {failed[0].error}
            </p>
          )}
          <details>
            <summary>Таблица точек</summary>
            <table>
              <thead>
                <tr><th>{label}</th><th>Запас, дБ</th><th>C/N, дБ</th><th>Скорость, Мбит/с</th><th>Связь</th></tr>
              </thead>
              <tbody>
                {result.points.map((p) => (
                  <tr key={p.value}>
                    <td>{fmt(p.value, 4)}</td>
                    <td className="num">{fmt(p.link_margin_db)}</td>
                    <td className="num">{fmt(p.cn_db)}</td>
                    <td className="num">{fmt(p.bit_rate_mbps)}</td>
                    <td>{p.error ?? (p.is_viable ? 'возможна' : 'невозможна')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </details>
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
      const value = Number(target.replace(',', '.'))
      if (!Number.isFinite(value)) throw new Error('Целевой запас должен быть числом')
      setTable(await runModCodTable(buildRequest(), value))
    })

  const best = table && table.best_index !== null ? table.rows[table.best_index] : null
  return (
    <div>
      <div className="row-fields">
        <label className="field">
          <span className="field-label">Целевой запас, дБ</span>
          <input type="text" value={target} onChange={(e) => setTarget(e.target.value)} />
        </label>
        <button type="button" onClick={submit} disabled={loading}>{loading ? 'Считаю…' : 'Сравнить ModCod'}</button>
      </div>
      {error && <pre className="error">{error}</pre>}
      {table && (
        <>
          <p className={best ? 'verdict-line ok' : 'verdict-line bad'}>
            {best
              ? `Самая быстрая рабочая комбинация: ${best.modulation} ${best.fec_rate} — ${fmt(best.bit_rate_mbps)} Мбит/с, запас ${fmt(best.link_margin_db)} дБ`
              : `Ни одна комбинация не даёт запас ${fmt(table.target_margin_db)} дБ`}
          </p>
          <table className="modcod-table">
            <thead>
              <tr><th>Модуляция</th><th>FEC</th><th>Скорость, Мбит/с</th><th>Треб. Eb/N0, дБ</th><th>Запас, дБ</th><th>Результат</th></tr>
            </thead>
            <tbody>
              {table.rows.map((r, i) => (
                <tr key={`${r.modulation}${r.fec_rate}`} className={i === table.best_index ? 'best' : r.is_viable ? '' : 'muted'}>
                  <td>{r.modulation}</td>
                  <td>{r.fec_rate}</td>
                  <td className="num">{fmt(r.bit_rate_mbps)}</td>
                  <td className="num">{fmt(r.required_eb_n0_db)}</td>
                  <td className="num">{fmt(r.link_margin_db)}</td>
                  <td>{r.error ?? (i === table.best_index ? 'лучшая' : r.is_viable ? 'подходит' : 'не хватает запаса')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}

function SolvePanel({ buildRequest }: AnalysisProps) {
  const { parameters, error: loadError } = useParameters(buildRequest)
  const [key, setKey] = useState('rx_antenna_diameter_m')
  const [target, setTarget] = useState('3')
  const [low, setLow] = useState('')
  const [high, setHigh] = useState('')
  const [result, setResult] = useState<SolveResult | null>(null)
  const { loading, error, run } = useAction()

  const select = (newKey: string, info = parameters.find((p) => p.key === newKey)) => {
    setKey(newKey)
    const [a, b] = suggestRange(newKey, info?.current_value ?? null)
    setLow(String(newKey === 'availability_pct' ? a : Number((a / 5).toPrecision(3))))
    setHigh(String(newKey === 'availability_pct' ? b : Number((b * 4).toPrecision(3))))
  }
  useEffect(() => {
    if (parameters.length > 0 && low === '') select(key)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [parameters])

  const submit = () =>
    run(async () => {
      const [t, a, b] = [target, low, high].map((v) => Number(v.replace(',', '.')))
      if (![t, a, b].every(Number.isFinite)) throw new Error('Целевой запас и границы диапазона должны быть числами')
      setResult(await runSolve(buildRequest(), key, t, a, b))
    })

  return (
    <div>
      <p className="hint">Находит значение параметра, при котором запас по линии равен заданному. Предполагается монотонная зависимость внутри диапазона.</p>
      <div className="row-fields">
        <ParameterSelect parameters={parameters} value={key} onChange={select} />
        <label className="field"><span className="field-label">Нужный запас, дБ</span><input type="text" value={target} onChange={(e) => setTarget(e.target.value)} /></label>
        <label className="field"><span className="field-label">Искать от</span><input type="text" value={low} onChange={(e) => setLow(e.target.value)} /></label>
        <label className="field"><span className="field-label">до</span><input type="text" value={high} onChange={(e) => setHigh(e.target.value)} /></label>
        <button type="button" onClick={submit} disabled={loading || parameters.length === 0}>{loading ? 'Считаю…' : 'Подобрать'}</button>
      </div>
      {(error ?? loadError) && <pre className="error">{error ?? loadError}</pre>}
      {result && result.status === 'solved' && result.value !== null && (
        <p className="verdict-line ok">
          {result.parameter.label}: <strong>{fmt(result.value, 4)} {result.parameter.unit}</strong> — запас {fmt(result.link_margin_db, 3)} дБ
        </p>
      )}
      {result && result.status !== 'solved' && <p className="verdict-line bad">{result.message}</p>}
    </div>
  )
}

export function Analysis({ buildRequest }: AnalysisProps) {
  const [tab, setTab] = useState<AnalysisTab>('Перебор параметра')
  return (
    <section className="card">
      <Tabs tabs={ANALYSIS_TABS} active={tab} onChange={setTab} />
      {tab === 'Перебор параметра' && <SweepPanel buildRequest={buildRequest} />}
      {tab === 'Сравнение ModCod' && <ModCodPanel buildRequest={buildRequest} />}
      {tab === 'Подбор значения' && <SolvePanel buildRequest={buildRequest} />}
    </section>
  )
}
