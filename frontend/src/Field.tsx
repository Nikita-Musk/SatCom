import { describeCoordinate, parseCoordinate, type Axis } from './coordinates'

/** Подпись поля: звёздочка у обязательных. Необязательные при пустом значении считаются автоматически (AUTO). */
function FieldLabel({ label, unit, required }: { label: string; unit?: string; required?: boolean }) {
  return (
    <span className="field-label">
      {label}
      {unit && <span className="unit">, {unit}</span>}
      {required && (
        <span className="required" title="Обязательное поле" aria-label="обязательное поле">
          {' '}*
        </span>
      )}
    </span>
  )
}

interface NumberFieldProps {
  label: string
  unit?: string
  value: string
  onChange: (value: string) => void
  hint?: string
  /** Обязательное поле: помечается «*», пустое значение подсвечивается. */
  required?: boolean
}

/** Числовое поле. Значение хранится строкой, чтобы можно было спокойно печатать "1." и "-". */
export function NumberField({ label, unit, value, onChange, hint, required }: NumberFieldProps) {
  const missing = required && value.trim() === ''
  return (
    <label className="field">
      <FieldLabel label={label} unit={unit} required={required} />
      <input
        type="text"
        inputMode="decimal"
        value={value}
        placeholder={required ? '' : 'AUTO'}
        aria-invalid={missing || undefined}
        aria-required={required || undefined}
        onChange={(e) => onChange(e.target.value)}
      />
      {missing && <span className="hint hint-error">Обязательное поле</span>}
      {hint && <span className="hint">{hint}</span>}
    </label>
  )
}

interface SelectFieldProps {
  label: string
  value: string
  options: string[]
  onChange: (value: string) => void
  required?: boolean
  /** Пустой вариант «AUTO (…)» в начале списка: значение '' означает автоматический выбор. */
  autoLabel?: string
}

export function SelectField({ label, value, options, onChange, required, autoLabel }: SelectFieldProps) {
  return (
    <label className="field">
      <FieldLabel label={label} required={required} />
      <select value={value} onChange={(e) => onChange(e.target.value)} aria-required={required || undefined}>
        {autoLabel !== undefined && <option value="">{autoLabel}</option>}
        {options.map((o) => (
          <option key={o} value={o}>
            {o}
          </option>
        ))}
      </select>
    </label>
  )
}

/** Выбор из пар «значение — подпись» с необязательным пустым вариантом AUTO. */
export function ChoiceField({
  label,
  value,
  choices,
  onChange,
  required,
  autoLabel,
  hint,
}: {
  label: string
  value: string
  choices: [string, string][]
  onChange: (value: string) => void
  required?: boolean
  autoLabel?: string
  hint?: string
}) {
  return (
    <label className="field">
      <FieldLabel label={label} required={required} />
      <select value={value} onChange={(e) => onChange(e.target.value)} aria-required={required || undefined}>
        {autoLabel !== undefined && <option value="">{autoLabel}</option>}
        {choices.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
      {hint && <span className="hint">{hint}</span>}
    </label>
  )
}

interface CoordinateFieldProps {
  label: string
  axis: Axis
  value: string
  onChange: (value: string) => void
  required?: boolean
}

/** Координата с буквой полушария: 60W, 32N, 55°45'N. Под полем показывается, как значение понято. */
export function CoordinateField({ label, axis, value, onChange, required }: CoordinateFieldProps) {
  const parsed = parseCoordinate(value, axis)
  return (
    <label className="field">
      <FieldLabel label={label} required={required} />
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={axis === 'lat' ? '55.75N' : '37.62E'}
        aria-invalid={!parsed.ok}
        aria-required={required || undefined}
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

/** Переключатель из нескольких вариантов, все на виду (для выбора, который меняет подстановку значений). */
export function RadioField({
  label,
  value,
  choices,
  onChange,
  required,
  hint,
}: {
  label: string
  value: string
  choices: [string, string][]
  onChange: (value: string) => void
  required?: boolean
  hint?: string
}) {
  return (
    <div className="field radio-field" role="radiogroup" aria-required={required || undefined}>
      <FieldLabel label={label} required={required} />
      <div className="radio-row">
        {choices.map(([v, text]) => (
          <label key={v} className={`radio-option${value === v ? ' selected' : ''}`}>
            <input type="radio" name={`radio-${label}`} value={v} checked={value === v} onChange={() => onChange(v)} />
            {text}
          </label>
        ))}
      </div>
      {hint && <span className="hint">{hint}</span>}
    </div>
  )
}
