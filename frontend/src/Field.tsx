import { describeCoordinate, parseCoordinate, type Axis } from './coordinates'

interface NumberFieldProps {
  label: string
  unit?: string
  value: string
  onChange: (value: string) => void
  hint?: string
}

/** Числовое поле. Значение хранится строкой, чтобы можно было спокойно печатать "1." и "-". */
export function NumberField({ label, unit, value, onChange, hint }: NumberFieldProps) {
  return (
    <label className="field">
      <span className="field-label">
        {label}
        {unit && <span className="unit">, {unit}</span>}
      </span>
      <input
        type="text"
        inputMode="decimal"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      {hint && <span className="hint">{hint}</span>}
    </label>
  )
}

interface SelectFieldProps {
  label: string
  value: string
  options: string[]
  onChange: (value: string) => void
}

export function SelectField({ label, value, options, onChange }: SelectFieldProps) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </label>
  )
}

interface CoordinateFieldProps {
  label: string
  axis: Axis
  value: string
  onChange: (value: string) => void
}

/** Координата с буквой полушария: 60W, 32N, 55°45'N. Под полем показывается, как значение понято. */
export function CoordinateField({ label, axis, value, onChange }: CoordinateFieldProps) {
  const parsed = parseCoordinate(value, axis)
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={axis === 'lat' ? '55.75N' : '37.62E'}
        aria-invalid={!parsed.ok}
      />
      {parsed.ok ? (
        <span className="hint">{describeCoordinate(parsed.value, axis)}</span>
      ) : (
        <span className="hint hint-error">{parsed.error}</span>
      )}
    </label>
  )
}

interface CheckboxFieldProps {
  label: string
  checked: boolean
  onChange: (checked: boolean) => void
}

export function CheckboxField({ label, checked, onChange }: CheckboxFieldProps) {
  return (
    <label className="checkbox">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>{label}</span>
    </label>
  )
}
