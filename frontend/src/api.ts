import type { BudgetRequest, BudgetResponse } from './budgetTypes'
import type {
  LinkBudgetRequest,
  LinkBudgetResponse,
  ModCodInfo,
  ModCodTable,
  ModemInfo,
  ScenarioOut,
  ScenarioSummary,
  SolveResult,
  SweepParameterInfo,
  SweepResult,
} from './types'

interface FieldError {
  loc: (string | number)[]
  msg: string
}

/** Превращает ответ с ошибкой (строка или список ошибок Pydantic) в читаемый текст. */
export function formatError(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return (detail as FieldError[])
      .map((e) => `${e.loc.filter((p) => p !== 'body').join(' → ')}: ${e.msg}`)
      .join('\n')
  }
  return 'Неизвестная ошибка'
}

async function call<T>(url: string, options?: { method?: string; body?: unknown }): Promise<T> {
  const response = await fetch(url, {
    method: options?.method ?? 'GET',
    headers: options?.body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: options?.body === undefined ? undefined : JSON.stringify(options.body),
  })
  if (response.status === 204) return undefined as T
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(formatError(body?.detail))
  return body as T
}

export const fetchModems = () => call<ModemInfo[]>('/api/v1/modems')

/** ModCod выбранного модема; без modemId — стандарт DVB-S2. */
export const fetchModCods = (modemId?: number) =>
  call<ModCodInfo[]>(modemId === undefined ? '/api/v1/modcods' : `/api/v1/modems/${modemId}/modcods`)

export const calculateLinkBudget = (request: LinkBudgetRequest) =>
  call<LinkBudgetResponse>('/api/v1/link-budget', { method: 'POST', body: request })

// --- сценарии ------------------------------------------------------------------------

export const listScenarios = () => call<ScenarioSummary[]>('/api/v1/scenarios')

export const getScenario = (id: number) => call<ScenarioOut>(`/api/v1/scenarios/${id}`)

export const createScenario = (name: string, description: string, request: LinkBudgetRequest) =>
  call<ScenarioOut>('/api/v1/scenarios', { method: 'POST', body: { name, description, request } })

export const updateScenario = (id: number, name: string, description: string, request: LinkBudgetRequest) =>
  call<ScenarioOut>(`/api/v1/scenarios/${id}`, { method: 'PUT', body: { name, description, request } })

export const deleteScenario = (id: number) => call<void>(`/api/v1/scenarios/${id}`, { method: 'DELETE' })

// --- анализ --------------------------------------------------------------------------

/** Параметры анализа с их текущими значениями в сценарии (для подсказки диапазона). */
export const fetchSweepParameters = (request: LinkBudgetRequest) =>
  call<SweepParameterInfo[]>('/api/v1/analysis/parameters', { method: 'POST', body: request })

export const runSweep = (request: LinkBudgetRequest, parameter: string, start: number, stop: number, steps: number) =>
  call<SweepResult>('/api/v1/analysis/sweep', { method: 'POST', body: { request, parameter, start, stop, steps } })

export const runModCodTable = (request: LinkBudgetRequest, targetMarginDb: number) =>
  call<ModCodTable>('/api/v1/analysis/modcods', { method: 'POST', body: { request, target_margin_db: targetMarginDb } })

export const runSolve = (request: LinkBudgetRequest, parameter: string, targetMarginDb: number, low: number, high: number) =>
  call<SolveResult>('/api/v1/analysis/solve', {
    method: 'POST',
    body: { request, parameter, target_margin_db: targetMarginDb, low, high },
  })

// --- бюджет линии (формат SatMaster) -----------------------------------------------------

export const calculateBudget = (request: BudgetRequest) =>
  call<BudgetResponse>('/api/v1/budget', { method: 'POST', body: request })
