import type {
  BudgetRequest,
  BudgetResponse,
  CountryInfo,
  ModCodTable,
  PlaceMatchInfo,
  NeighbourCandidate,
  SatelliteInfo,
  SatelliteProfileData,
  SatmasterCompareResult,
  SatmasterWeather,
  ScenarioOut,
  ScenarioSummary,
  SensitivityResult,
  SweepParameterInfo,
  SweepResult,
} from './budgetTypes'
import type { NetworkRequest, NetworkResponse } from './networkTypes'
import type { ModCodInfo, ModemInfo } from './types'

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

/** ModCod выбранного модема; без модема — выбранный стандарт (по умолчанию DVB-S2). */
export const fetchModCods = (modemId?: number, standard?: string) =>
  call<ModCodInfo[]>(
    modemId === undefined
      ? `/api/v1/modcods?standard=${encodeURIComponent(standard || 'DVB-S2')}`
      : `/api/v1/modems/${modemId}/modcods`,
  )

// --- сценарии ------------------------------------------------------------------------

export const listScenarios = () => call<ScenarioSummary[]>('/api/v1/scenarios')

export const getScenario = (id: number) => call<ScenarioOut>(`/api/v1/scenarios/${id}`)

export const createScenario = (name: string, description: string, request: BudgetRequest) =>
  call<ScenarioOut>('/api/v1/scenarios', { method: 'POST', body: { name, description, request } })

export const updateScenario = (id: number, name: string, description: string, request: BudgetRequest) =>
  call<ScenarioOut>(`/api/v1/scenarios/${id}`, { method: 'PUT', body: { name, description, request } })

export const deleteScenario = (id: number) => call<void>(`/api/v1/scenarios/${id}`, { method: 'DELETE' })

// --- анализ --------------------------------------------------------------------------

/** Параметры анализа с их текущими значениями в сценарии (для подсказки диапазона). */
export const fetchSweepParameters = (request: BudgetRequest) =>
  call<SweepParameterInfo[]>('/api/v1/analysis/parameters', { method: 'POST', body: request })

export const runSweep = (request: BudgetRequest, parameter: string, start: number, stop: number, steps: number) =>
  call<SweepResult>('/api/v1/analysis/sweep', { method: 'POST', body: { request, parameter, start, stop, steps } })

export const runModCodTable = (request: BudgetRequest, targetMarginDb: number) =>
  call<ModCodTable>('/api/v1/analysis/modcods', { method: 'POST', body: { request, target_margin_db: targetMarginDb } })

// --- бюджет линии (формат SatMaster) -----------------------------------------------------

export const calculateBudget = (request: BudgetRequest) =>
  call<BudgetResponse>('/api/v1/budget', { method: 'POST', body: request })

/** Как далеко результат может уйти из-за значений, которые программа выбрала сама. */
export const analyseSensitivity = (request: BudgetRequest) =>
  call<SensitivityResult>('/api/v1/analysis/sensitivity', { method: 'POST', body: request })

// --- сеть: несколько несущих в одном транспондере -------------------------------------------

export const calculateNetwork = (request: NetworkRequest) =>
  call<NetworkResponse>('/api/v1/network/calculate', { method: 'POST', body: request })

// --- справочники: спутники и места станций -----------------------------------------------

export const fetchSatellites = (query = '', all = false) =>
  call<SatelliteInfo[]>(`/api/v1/satellites?q=${encodeURIComponent(query)}&all=${all}`)

/** Спутники каталога, удерживающие слот рядом с заданным долготой, ближайшие первыми. */
export const fetchNeighbourCandidates = (longitudeDeg: number, windowDeg = 6) =>
  call<NeighbourCandidate[]>(`/api/v1/satellites/neighbours?longitude_deg=${longitudeDeg}&window_deg=${windowDeg}`)

export const fetchCountries = () => call<CountryInfo[]>('/api/v1/countries')

/** Города всего мира по мере ввода (английское или русское название; регистр, апострофы, пробелы и дефисы не важны). */
export const searchPlaces = (query: string, country = '', limit = 12) =>
  call<PlaceMatchInfo[]>(
    `/api/v1/places/search?q=${encodeURIComponent(query)}&limit=${limit}${country ? `&country=${encodeURIComponent(country)}` : ''}`,
  )

export const saveSatelliteProfile = (satelliteId: number, profile: SatelliteProfileData) =>
  call<SatelliteProfileData>(`/api/v1/satellites/${satelliteId}/profile`, { method: 'PUT', body: profile })

export const deleteSatelliteProfile = (satelliteId: number) =>
  call<void>(`/api/v1/satellites/${satelliteId}/profile`, { method: 'DELETE' })

// --- сверка с отчётом SatMaster Pro -----------------------------------------------------------

export const compareSatmaster = (html: string, weather: SatmasterWeather) =>
  call<SatmasterCompareResult>('/api/v1/satmaster/compare', { method: 'POST', body: { html, weather } })
