import type { LinkBudgetRequest, LinkBudgetResponse, ModCodInfo, ModemInfo } from './types'

interface FieldError {
  loc: (string | number)[]
  msg: string
}

/** Превращает ответ 422 (строка или список ошибок Pydantic) в читаемый текст. */
function formatError(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return (detail as FieldError[])
      .map((e) => `${e.loc.filter((p) => p !== 'body').join(' → ')}: ${e.msg}`)
      .join('\n')
  }
  return 'Неизвестная ошибка'
}

export async function fetchModems(): Promise<ModemInfo[]> {
  const response = await fetch('/api/v1/modems')
  if (!response.ok) throw new Error('Не удалось загрузить список модемов')
  return response.json()
}

/** ModCod выбранного модема; без modemId — стандарт DVB-S2. */
export async function fetchModCods(modemId?: number): Promise<ModCodInfo[]> {
  const url = modemId === undefined ? '/api/v1/modcods' : `/api/v1/modems/${modemId}/modcods`
  const response = await fetch(url)
  if (!response.ok) throw new Error('Не удалось загрузить список ModCod')
  return response.json()
}

export async function calculateLinkBudget(
  request: LinkBudgetRequest,
): Promise<LinkBudgetResponse> {
  const response = await fetch('/api/v1/link-budget', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  })
  const body = await response.json().catch(() => null)
  if (!response.ok) throw new Error(formatError(body?.detail))
  return body as LinkBudgetResponse
}
