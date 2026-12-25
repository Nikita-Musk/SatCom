import type { KeyboardEvent } from 'react'

/** Ctrl+Enter (⌘+Enter на Mac) из любого поля формы, в том числе из списка, запускает расчёт. */
export function submitOnCtrlEnter(event: KeyboardEvent<HTMLFormElement>) {
  if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
    event.preventDefault()
    event.currentTarget.requestSubmit()
  }
}
