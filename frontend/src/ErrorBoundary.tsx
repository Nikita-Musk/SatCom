import { Component, type ErrorInfo, type ReactNode } from 'react'
import { clearStored } from './persist'

interface State {
  error: Error | null
}

/**
 * Ошибка при отображении не оставляет пустую страницу: показывается, что случилось, и выход — перезагрузить или
 * забыть сохранённые в браузере данные формы (если ошибку вызывают они).
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('SatCom: ошибка отображения', error, info.componentStack)
  }

  render() {
    const { error } = this.state
    if (!error) return this.props.children
    return (
      <main>
        <section className="card error-screen" role="alert">
          <h3>Страница не смогла отобразиться</h3>
          <p>Расчёт и данные на сервере не затронуты. Обычно помогает перезагрузка; если ошибка повторяется, её могут вызывать данные формы, сохранённые в этом браузере.</p>
          <pre className="error">{error.message}</pre>
          <div className="actions">
            <button type="button" onClick={() => window.location.reload()}>
              Перезагрузить
            </button>
            <button
              type="button"
              className="secondary"
              onClick={() => {
                clearStored()
                window.location.reload()
              }}
            >
              Забыть сохранённые данные и перезагрузить
            </button>
          </div>
        </section>
      </main>
    )
  }
}
