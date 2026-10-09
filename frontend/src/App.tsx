import { useEffect, useState, type FormEvent } from 'react'
import { calculateLinkBudget, fetchModCods, fetchModems } from './api'
import { defaultForm, toRequest, type FormState } from './form'
import { DownlinkInputs, GeneralInputs, InterferenceEditor, UplinkInputs, type SetField } from './Inputs'
import { DownlinkResults, Summary, UplinkResults } from './Results'
import { Tabs } from './Tabs'
import type { LinkBudgetResponse, ModCodInfo, ModemInfo } from './types'

const TABS = ['Uplink', 'Downlink'] as const
type Tab = (typeof TABS)[number]

export default function App() {
  const [form, setForm] = useState<FormState>(defaultForm)
  const [modcods, setModcods] = useState<ModCodInfo[]>([])
  const [modems, setModems] = useState<ModemInfo[]>([])
  const [result, setResult] = useState<LinkBudgetResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [tab, setTab] = useState<Tab>('Uplink')

  const set: SetField = (key, value) => setForm((prev) => ({ ...prev, [key]: value }))

  useEffect(() => {
    fetchModems()
      .then(setModems)
      .catch((e: Error) => setError(e.message))
  }, [])

  // ModCod зависят от выбранного модема (пустой выбор — стандарт DVB-S2)
  useEffect(() => {
    const modemId = form.modem_id === '' ? undefined : Number(form.modem_id)
    fetchModCods(modemId)
      .then((list) => {
        setModcods(list)
        // Если текущая пара модуляция/FEC не поддерживается — выбираем первую доступную
        setForm((prev) => {
          if (list.some((m) => m.modulation === prev.modulation && m.fec_rate === prev.fec_rate)) {
            return prev
          }
          const fallback = list.find((m) => m.modulation === prev.modulation) ?? list[0]
          return fallback ? { ...prev, modulation: fallback.modulation, fec_rate: fallback.fec_rate } : prev
        })
      })
      .catch((e: Error) => setError(e.message))
  }, [form.modem_id])

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setLoading(true)
    try {
      setResult(await calculateLinkBudget(toRequest(form)))
    } catch (e) {
      setResult(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  return (
    <main>
      <header>
        <h1>SatCom</h1>
        <p>Сквозной расчёт бюджета спутниковой линии, DVB-S2</p>
      </header>

      <form onSubmit={onSubmit}>
        <GeneralInputs form={form} set={set} modems={modems} modcods={modcods} />

        <Tabs tabs={TABS} active={tab} onChange={setTab} />
        {tab === 'Uplink' ? <UplinkInputs form={form} set={set} /> : <DownlinkInputs form={form} set={set} />}

        <InterferenceEditor form={form} set={set} />

        <div className="actions">
          <button type="submit" disabled={loading}>
            {loading ? 'Считаю…' : 'Рассчитать'}
          </button>
          <button type="button" className="secondary" onClick={() => setForm(defaultForm)}>
            Сбросить
          </button>
        </div>
      </form>

      {error && <pre className="error">{error}</pre>}
      {result && (
        <div className="results">
          <Summary result={result} />
          <Tabs tabs={TABS} active={tab} onChange={setTab} />
          {tab === 'Uplink' ? <UplinkResults result={result} /> : <DownlinkResults result={result} />}
        </div>
      )}
    </main>
  )
}
