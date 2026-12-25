import { useId, useState, type KeyboardEvent, type MouseEvent } from 'react'
import { describeCoordinate, parseCoordinate, type Axis } from './coordinates'

/** Значок «?»: подробное пояснение открывается по клику; короткая подсказка AUTO живёт в тултипе по наведению. */
export function Info({ text }: { text: string }) {
  const [open, setOpen] = useState(false)
  // кнопка внутри <label>: клик не должен переключать галочку или фокусировать поле
  const toggle = (e: MouseEvent) => {
    e.preventDefault()
    e.stopPropagation()
    setOpen(!open)
  }
  return (
    <span className="info">
      <button type="button" className="info-button" aria-label="Пояснение" aria-expanded={open} title={open ? undefined : text} onClick={toggle} onBlur={() => setOpen(false)}>
        ?
      </button>
      {open && (
        <span className="info-pop" role="tooltip">
          {text}
        </span>
      )}
    </span>
  )
}

/** Короткая подсказка AUTO: скрыта, всплывает при наведении на поле или фокусе в нём. */
function HintTip({ id, text }: { id: string; text: string }) {
  return (
    <span id={id} className="hint-tip" role="tooltip">
      {text}
    </span>
  )
}

/** Подпись поля: звёздочка у обязательных. Необязательные при пустом значении считаются автоматически (AUTO). */
function FieldLabel({ id, label, unit, required, info }: { id?: string; label: string; unit?: string; required?: boolean; info?: string }) {
  return (
    <span className="field-label" id={id}>
      {label}
      {unit && <span className="unit">, {unit}</span>}
      {required && (
        <span className="required" title="Обязательное поле" aria-label="обязательное поле">
          {' '}*
        </span>
      )}
      {info && <Info text={info} />}
    </span>
  )
}

/** Aria-связи подписи и тултипа с контролом; Escape прячет тултип без смены фокуса, уход указателя возвращает его. */
function useFieldA11y(hint: string | undefined) {
  const id = useId()
  const [dismissed, setDismissed] = useState(false)
  return {
    labelId: `${id}-label`,
    tipId: hint ? `${id}-tip` : undefined,
    dismissed,
    onKeyDown: (e: KeyboardEvent) => {
      if (e.key === 'Escape') setDismissed(true)
    },
    onPointerLeave: () => setDismissed(false),
  }
}

interface NumberFieldProps {
  label: string
  unit?: string
  value: string
  onChange: (value: string) => void
  hint?: string
  /** Подробное пояснение за значком «?» у подписи. */
  info?: string
  /** Обязательное поле: помечается «*», пустое значение подсвечивается. */
  required?: boolean
}

/** Числовое поле. Значение хранится строкой, чтобы можно было спокойно печатать "1." и "-". */
export function NumberField({ label, unit, value, onChange, hint, info, required }: NumberFieldProps) {
  const missing = required && value.trim() === ''
  const a11y = useFieldA11y(hint)
  return (
    <label className="field" data-tip-off={a11y.dismissed || undefined} onKeyDown={a11y.onKeyDown} onPointerLeave={a11y.onPointerLeave}>
      <FieldLabel id={a11y.labelId} label={label} unit={unit} required={required} info={info} />
      <input
        type="text"
        inputMode="decimal"
        value={value}
        placeholder={required ? '' : 'AUTO'}
        aria-invalid={missing || undefined}
        aria-required={required || undefined}
        aria-labelledby={a11y.labelId}
        aria-describedby={a11y.tipId}
        onChange={(e) => onChange(e.target.value)}
      />
      {missing && <span className="hint hint-error">Обязательное поле</span>}
      {hint && a11y.tipId && <HintTip id={a11y.tipId} text={hint} />}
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
  info?: string
}

export function SelectField({ label, value, options, onChange, required, autoLabel, info }: SelectFieldProps) {
  return (
    <label className="field">
      <FieldLabel label={label} required={required} info={info} />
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
  info,
}: {
  label: string
  value: string
  choices: [string, string][]
  onChange: (value: string) => void
  required?: boolean
  autoLabel?: string
  hint?: string
  info?: string
}) {
  const a11y = useFieldA11y(hint)
  return (
    <label className="field" data-tip-off={a11y.dismissed || undefined} onKeyDown={a11y.onKeyDown} onPointerLeave={a11y.onPointerLeave}>
      <FieldLabel id={a11y.labelId} label={label} required={required} info={info} />
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-required={required || undefined}
        aria-labelledby={a11y.labelId}
        aria-describedby={a11y.tipId}
      >
        {autoLabel !== undefined && <option value="">{autoLabel}</option>}
        {choices.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
      {hint && a11y.tipId && <HintTip id={a11y.tipId} text={hint} />}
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

/** Координата с буквой полушария: 60W, 32N, 55°45'N. Как значение понято, видно в тултипе по наведению. */
export function CoordinateField({ label, axis, value, onChange, required }: CoordinateFieldProps) {
  const parsed = parseCoordinate(value, axis)
  const a11y = useFieldA11y(parsed.ok ? describeCoordinate(parsed.value, axis) : undefined)
  return (
    <label className="field" data-tip-off={a11y.dismissed || undefined} onKeyDown={a11y.onKeyDown} onPointerLeave={a11y.onPointerLeave}>
      <FieldLabel id={a11y.labelId} label={label} required={required} />
      <input
        type="text"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={axis === 'lat' ? '55.75N' : '37.62E'}
        aria-invalid={!parsed.ok}
        aria-required={required || undefined}
        aria-labelledby={a11y.labelId}
        aria-describedby={a11y.tipId}
      />
      {parsed.ok ? (
        a11y.tipId && <HintTip id={a11y.tipId} text={describeCoordinate(parsed.value, axis)} />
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
  info?: string
}

export function CheckboxField({ label, checked, onChange, info }: CheckboxFieldProps) {
  return (
    <label className="checkbox">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        {label}
        {info && <Info text={info} />}
      </span>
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
  info,
}: {
  label: string
  value: string
  choices: [string, string][]
  onChange: (value: string) => void
  required?: boolean
  hint?: string
  info?: string
}) {
  const a11y = useFieldA11y(hint)
  return (
    <div
      className="field radio-field"
      role="radiogroup"
      aria-required={required || undefined}
      aria-labelledby={a11y.labelId}
      aria-describedby={a11y.tipId}
      data-tip-off={a11y.dismissed || undefined}
      onKeyDown={a11y.onKeyDown}
      onPointerLeave={a11y.onPointerLeave}
    >
      <FieldLabel id={a11y.labelId} label={label} required={required} info={info} />
      <div className="radio-row">
        {choices.map(([v, text]) => (
          <label key={v} className={`radio-option${value === v ? ' selected' : ''}`}>
            <input type="radio" name={`radio-${label}`} value={v} checked={value === v} onChange={() => onChange(v)} />
            {text}
          </label>
        ))}
      </div>
      {hint && a11y.tipId && <HintTip id={a11y.tipId} text={hint} />}
    </div>
  )
}
