import type { KeyboardEvent } from 'react'

/** Ctrl+Enter (⌘+Enter на Mac) из любого поля формы, в том числе из списка, запускает расчёт. */
export function submitOnCtrlEnter(event: KeyboardEvent<HTMLFormElement>) {
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    event.currentTarget.requestSubmit()
  }
}

const MISSING_SHOWN = 3

/** Кнопки формы, закреплённые внизу экрана: длинную форму не нужно прокручивать до конца, чтобы посчитать. */
export function ActionBar({
  loading,
  label,
  loadingLabel,
  missing,
  onReset,
}: {
  loading: boolean
  label: string
  loadingLabel: string
  missing: string[]
  onReset: () => void
}) {
  const shown = missing.slice(0, MISSING_SHOWN).join(', ') + (missing.length > MISSING_SHOWN ? ` и ещё ${missing.length - MISSING_SHOWN}` : '')
  return (
    <div className="action-bar">
      <button type="submit" disabled={loading}>
        {loading ? loadingLabel : label}
      </button>
      <button type="button" className="secondary" onClick={() => window.confirm('Сбросить все введённые данные к значениям по умолчанию?') && onReset()}>
        Сбросить
      </button>
      {missing.length > 0 ? (
        <span className="hint hint-error" role="alert" title={missing.join(', ')}>
          Не заполнены обязательные поля: {shown}.
        </span>
      ) : (
        <span className="hint action-shortcut">Ctrl+Enter — рассчитать</span>
      )}
    </div>
  )
}

/** Результат посчитан по прежним данным: форма с тех пор изменилась. */
export function StaleNotice() {
  return (
    <p className="stale-notice no-print" role="status">
      Данные формы изменены после расчёта: результат ниже относится к прежним данным. Пересчитайте, чтобы обновить.
    </p>
  )
}
