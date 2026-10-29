import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ActionBar, StaleNotice } from './ActionBar'
import { submitOnCtrlEnter } from './formKeys'
import { analyseSensitivity, calculateBudget, fetchModCods, fetchModems } from './api'
import { BudgetDownlinkInputs, BudgetGeneralInputs, BudgetUplinkInputs, QuickInputs } from './BudgetInputs'
import { BudgetReportView } from './BudgetReportView'
import { budgetToCsv } from './budgetReport'
import { defaultBudgetForm, missingRequired, toBudgetRequest, type BudgetForm } from './budgetForm'
import type { BudgetResponse, SensitivityResult } from './budgetTypes'
import { downloadCsv } from './exportCsv'
import { SensitivityView } from './SensitivityView'
import { Tabs } from './Tabs'
import type { ModCodInfo, ModemInfo } from './types'

const TABS = ['Uplink', 'Downlink'] as const
type Tab = (typeof TABS)[number]

interface BudgetPageProps {
  /** quick — только обязательные поля, остальное AUTO; full — все поля. Движок и результат общие. */
  view: 'quick' | 'full'
  form: BudgetForm
  onFormChange: (form: BudgetForm) => void
  response: BudgetResponse | null
  /** Форма изменилась после расчёта: показанный результат относится к прежним данным. */
  stale?: boolean
  onResponse: (response: BudgetResponse | null, calculatedFor?: BudgetForm) => void
}

/** Бюджет линии в формате SatMaster: ввод (общие данные + вкладки Uplink / Downlink) и полный отчёт. */
export function BudgetPage({ view, form, onFormChange, response, stale = false, onResponse }: BudgetPageProps) {
  const [tab, setTab] = useState<Tab>('Uplink')
  const [modems, setModems] = useState<ModemInfo[]>([])
  const [modcods, setModcods] = useState<ModCodInfo[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [sensitivity, setSensitivity] = useState<SensitivityResult | null>(null)
  const [analysing, setAnalysing] = useState(false)
  const resultsRef = useRef<HTMLDivElement>(null)

  const update = (change: Partial<BudgetForm>) => onFormChange({ ...form, ...change })

  useEffect(() => {
    let cancelled = false
    fetchModems()
      .then((list) => !cancelled && setModems(list))
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
  }, [])

  // ModCod зависят от выбранного модема, а без него — от стандарта (пусто — DVB-S2)
  useEffect(() => {
    let cancelled = false
    const modemId = form.modem_id === '' ? undefined : Number(form.modem_id)
    fetchModCods(modemId, form.standard)
      .then((list) => {
        if (cancelled) return
        setModcods(list)
        if (!list.some((m) => m.modulation === form.modulation && m.fec_rate === form.fec_rate) && list.length > 0) {
          const fallback = list.find((m) => m.modulation === form.modulation) ?? list[0]
          onFormChange({ ...form, modulation: fallback.modulation, fec_rate: fallback.fec_rate })
        }
      })
      .catch((e: Error) => !cancelled && setError(e.message))
    return () => {
      cancelled = true
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- перезагружаем ModCod только при смене модема или стандарта
  }, [form.modem_id, form.standard])

  const missing = missingRequired(form)

  async function onSubmit(event: FormEvent) {
    event.preventDefault()
    setError(null)
    setSensitivity(null)
    setLoading(true)
    try {
      onResponse(await calculateBudget(toBudgetRequest(form)), form)
      // результат под длинной формой: показать его сразу
      requestAnimationFrame(() => resultsRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    } catch (e) {
      onResponse(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setLoading(false)
    }
  }

  async function onSensitivity() {
    setError(null)
    setAnalysing(true)
    try {
      setSensitivity(await analyseSensitivity(toBudgetRequest(form)))
    } catch (e) {
      setSensitivity(null)
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      setAnalysing(false)
    }
  }

  return (
    <div>
      <form onSubmit={onSubmit} onKeyDown={submitOnCtrlEnter} className="no-print">
        {view === 'quick' ? (
          <QuickInputs form={form} update={update} modems={modems} modcods={modcods} />
        ) : (
          <>
            <BudgetGeneralInputs form={form} update={update} modems={modems} modcods={modcods} />
            <Tabs tabs={TABS} active={tab} onChange={setTab} />
            {tab === 'Uplink' ? <BudgetUplinkInputs form={form} update={update} /> : <BudgetDownlinkInputs form={form} update={update} />}
          </>
        )}
        <ActionBar
          loading={loading}
          label="Рассчитать бюджет"
          loadingLabel="Считаю…"
          missing={missing}
          onReset={() => {
            onFormChange(defaultBudgetForm)
            onResponse(null)
            setSensitivity(null)
          }}
        />
      </form>

      {error && <pre className="error no-print">{error}</pre>}
      {response && (
        <div ref={resultsRef} className="results-block">
          {stale && <StaleNotice />}
          <div className="actions no-print">
            <button type="button" className="secondary" onClick={() => downloadCsv('satcom-budget.csv', budgetToCsv(response))}>
              Скачать CSV
            </button>
            <button type="button" className="secondary" onClick={() => window.print()}>Печать / PDF</button>
            <button type="button" className="secondary" disabled={analysing} onClick={onSensitivity}>
              {analysing ? 'Оцениваю…' : 'Оценить разброс'}
            </button>
          </div>
          <BudgetReportView response={response} />
          {sensitivity && <SensitivityView result={sensitivity} />}
        </div>
      )}
    </div>
  )
}
