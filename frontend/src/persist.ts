/**
 * Введённые данные переживают перезагрузку страницы: формы хранятся в localStorage этого браузера.
 * Хранилище может быть недоступно (приватное окно, запрет сайта) — тогда всё работает как без него.
 */

const PREFIX = 'satcom.v1.'

const isPlainObject = (value: unknown): value is Record<string, unknown> =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

/**
 * Сохранённое значение поверх значений по умолчанию: берутся только известные поля того же типа,
 * поэтому форма старой версии (без новых полей или с удалёнными) не ломает приложение.
 */
export function mergeDefaults<T>(defaults: T, stored: unknown): T {
  if (Array.isArray(defaults)) {
    if (!Array.isArray(stored) || stored.length === 0) return defaults
    const template = defaults[0]
    // пустой массив по умолчанию (например соседи): хранимое берём как есть
    if (template === undefined) return stored as T
    // элементы дополняются по образцу; длина хранится (станций и направлений звезды — любое число)
    const source = stored.length > 32 ? stored.slice(0, 32) : stored
    return source.map((item, i) => mergeDefaults(defaults[i] ?? template, item)) as T
  }
  if (isPlainObject(defaults)) {
    if (!isPlainObject(stored)) return defaults
    const merged: Record<string, unknown> = {}
    for (const [key, value] of Object.entries(defaults)) merged[key] = key in stored ? mergeDefaults(value, stored[key]) : value
    return merged as T
  }
  return typeof stored === typeof defaults ? (stored as T) : defaults
}

/**
 * Сохранённое значение; `upgrade` переводит запись старой версии формы (например, у которой умолчание поля было другим)
 * до слияния со значениями по умолчанию.
 */
export function loadStored<T>(key: string, defaults: T, upgrade?: (stored: Record<string, unknown>) => unknown): T {
  try {
    const text = window.localStorage.getItem(PREFIX + key)
    if (text === null) return defaults
    const stored: unknown = JSON.parse(text)
    return mergeDefaults(defaults, upgrade && isPlainObject(stored) ? upgrade(stored) : stored)
  } catch {
    return defaults
  }
}

/** Забыть всё, что приложение сохранило в этом браузере (формы, раздел, недавние города). */
export function clearStored(): void {
  try {
    const keys = Array.from({ length: window.localStorage.length }, (_, i) => window.localStorage.key(i)).filter((k) => k?.startsWith(PREFIX))
    for (const key of keys) if (key) window.localStorage.removeItem(key)
  } catch {
    // хранилище недоступно: забывать нечего
  }
}

export function saveStored(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(PREFIX + key, JSON.stringify(value))
  } catch {
    // хранилище недоступно или переполнено: данные просто не запомнятся
  }
}
