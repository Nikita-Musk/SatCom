import type { SensitivityResult } from './budgetTypes'

const signed = (value: number | null) => (value === null ? 'не сходится' : `${value > 0 ? '+' : ''}${value.toFixed(2)}`)

/** Разброс результата из-за значений, которые программа выбрала сама: чего стоит уточнить в первую очередь. */
export function SensitivityView({ result }: { result: SensitivityResult }) {
  return (
    <section className="card sensitivity" aria-label="Разброс результата">
      <h3>Разброс результата из-за значений AUTO</h3>
      <p className="verdict-margin">
        Мощность HPA {result.hpa_power_w.toFixed(2)} Вт, худший запас {result.worst_margin_db.toFixed(2)} дБ. Выбранные программой значения
        сдвигают результат примерно на ±{result.spread_db.toFixed(1)} дБ мощности.
      </p>
      <table className="report-table">
        <thead>
          <tr>
            <th>Значение</th>
            <th className="num">Выбрано</th>
            <th className="num">±</th>
            <th className="num">Запас при меньшем, дБ</th>
            <th className="num">Запас при большем, дБ</th>
            <th className="num">В мощности, дБ</th>
          </tr>
        </thead>
        <tbody>
          {result.items.map((item) => (
            <tr key={item.key}>
              <td>{item.label}</td>
              <td className="num">{item.base_value.toFixed(2)} {item.unit}</td>
              <td className="num">{item.step}</td>
              <td className="num">{signed(item.margin_change_minus_db)}</td>
              <td className="num">{signed(item.margin_change_plus_db)}</td>
              <td className="num">{item.power_equivalent_db.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="hint">{result.note}</p>
    </section>
  )
}
