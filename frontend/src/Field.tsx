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
