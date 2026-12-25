import { useEffect, useId, useRef, useState, type KeyboardEvent } from 'react'
import { fetchCountries, fetchSatellites, searchPlaces } from './api'
import type { CountryInfo, PlaceMatchInfo, SatelliteInfo } from './budgetTypes'
import { formatCoordinate } from './coordinates'
import { Info } from './Field'
import { loadStored, saveStored } from './persist'
import { formatPopulation, matchRange, normalizeName, splitCityCountry } from './placeSearch'

const message = (e: unknown) => (e instanceof Error ? e.message : String(e))

export const formatSlot = (longitude: number) => `${Number(Math.abs(longitude).toFixed(2))}°${longitude >= 0 ? 'E' : 'W'}`

const RECENT_KEY = 'recentPlaces'
const RECENT_SHOWN = 6
const SEARCH_DELAY_MS = 120

/** Название с подсвеченным куском, который совпал с запросом. */
function Highlighted({ text, query }: { text: string; query: string }) {
  const range = matchRange(text, query)
  if (!range) return <>{text}</>
  return (
    <>
      {text.slice(0, range[0])}
      <mark>{text.slice(range[0], range[1])}</mark>
      {text.slice(range[1])}
    </>
  )
}

const SEARCH_INFO =
  'Английское или русское название, по всему миру; регистр, апострофы, пробелы и дефисы не важны (almetyevsk = Al’met’yevsk). ' +
  'Страну можно уточнить через запятую: «moscow, ru», «лондон, gb», «москва, россия». Стрелки — выбор, Enter — подставить координаты, Esc — закрыть.'

const placeLabel = (p: PlaceMatchInfo) => `${p.name_en}, ${p.country_name_en}`

/**
 * Поиск города по всему миру по мере ввода: английское или русское название, регистр, апострофы, пробелы и дефисы
 * не важны (almetyevsk = Al’met’yevsk); страна уточняется через запятую («moscow, us», «москва, россия»). Стрелки — выбор,
 * Enter — подставить, Esc — закрыть; без запроса показываются недавние города. Подставляет координаты в поля станции.
 */
export function CitySearch({ onPick }: { onPick: (latitude: string, longitude: string, place: PlaceMatchInfo) => void }) {
  const listId = useId()
  const [countries, setCountries] = useState<CountryInfo[] | null>(null)
  const [query, setQuery] = useState('')
  const [results, setResults] = useState<PlaceMatchInfo[]>([])
  const [recent, setRecent] = useState<PlaceMatchInfo[]>(() => loadStored<PlaceMatchInfo[]>(RECENT_KEY, []))
  const [open, setOpen] = useState(false)
  const [active, setActive] = useState(0)
  const [searched, setSearched] = useState('')
  const [picked, setPicked] = useState<PlaceMatchInfo | null>(null)
  const [error, setError] = useState<string | null>(null)
  const request = useRef(0)

  useEffect(() => {
    let cancelled = false
    fetchCountries()
      .then((list) => !cancelled && setCountries(list))
      .catch((e) => !cancelled && setError(message(e)))
    return () => {
      cancelled = true
    }
  }, [])

  // запрос уходит после короткой паузы в наборе; ответ на устаревший запрос отбрасывается
  useEffect(() => {
    const typed = query.trim()
    // пустой запрос и подпись выбранного города не ищутся: тогда показываются недавние, прежний ответ не нужен
    if (normalizeName(typed) === '' || (picked && typed === placeLabel(picked))) return
    const id = ++request.current
    const timer = window.setTimeout(() => {
      searchPlaces(typed)
        .then((list) => {
          if (id !== request.current) return
          setResults(list)
          setSearched(typed)
          setActive(0)
          setError(null)
        })
        .catch((e) => id === request.current && setError(message(e)))
    }, SEARCH_DELAY_MS)
    return () => window.clearTimeout(timer)
  }, [query, picked])

  const typing = normalizeName(query) !== '' && !(picked && query === placeLabel(picked))
  // подсвечивается только название города: страна после запятой — уточнение
  const [cityPart, countryPart] = splitCityCountry(query)
  const options = typing ? results : recent
  const choose = (place: PlaceMatchInfo) => {
    setPicked(place)
    setQuery(placeLabel(place))
    setOpen(false)
    const next = [place, ...recent.filter((p) => p.id !== place.id)].slice(0, RECENT_SHOWN)
    setRecent(next)
    saveStored(RECENT_KEY, next)
    onPick(formatCoordinate(place.latitude_deg, 'lat'), formatCoordinate(place.longitude_deg, 'lon'), place)
  }

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault()
      if (!open) return setOpen(true)
      if (options.length === 0) return
      setActive((i) => (i + (e.key === 'ArrowDown' ? 1 : options.length - 1)) % options.length)
    } else if (e.key === 'Enter' && !e.ctrlKey && !e.metaKey) {
      // Enter в поиске выбирает город, а не отправляет форму расчёта
      e.preventDefault()
      if (open && options[active]) choose(options[active])
    } else if (e.key === 'Escape') {
      setOpen(false)
    }
  }

  const showList = open && (options.length > 0 || (typing && searched !== ''))
  return (
    <div className="city-search">
      <div className="field city-query">
        <label className="field-label" htmlFor={`${listId}-input`}>
          Поиск города
          <Info text={SEARCH_INFO} />
        </label>
        <div className="city-box">
          <input
            id={`${listId}-input`}
            type="search"
            role="combobox"
            aria-expanded={showList}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={showList && options[active] ? `${listId}-${active}` : undefined}
            autoComplete="off"
            spellCheck={false}
            value={query}
            placeholder="Например: Moscow или москва, ru"
            onChange={(e) => {
              setQuery(e.target.value)
              setPicked(null)
              setOpen(true)
              setActive(0)
            }}
            onFocus={() => setOpen(true)}
            onBlur={() => setOpen(false)}
            onKeyDown={onKeyDown}
          />
          {showList && (
            <ul className="city-list" role="listbox" id={listId}>
              {!typing && <li className="city-list-title" role="presentation">Недавние</li>}
              {options.map((place, index) => (
                <li
                  key={place.id}
                  id={`${listId}-${index}`}
                  role="option"
                  aria-selected={index === active}
                  className={index === active ? 'active' : undefined}
                  onMouseDown={(e) => e.preventDefault()}
                  onMouseEnter={() => setActive(index)}
                  onClick={() => choose(place)}
                >
                  <span className="city-name">
                    <Highlighted text={place.name_en} query={typing ? cityPart : ''} />
                    {place.name !== place.name_en && (
                      <span className="city-alias">
                        {' '}
                        · <Highlighted text={place.name} query={typing ? cityPart : ''} />
                      </span>
                    )}
                  </span>
                  <span className="city-meta">
                    {place.country_name_en}
                    {place.population > 0 && ` · ${formatPopulation(place.population)}`}
                    {' · '}
                    {formatCoordinate(place.latitude_deg, 'lat')} {formatCoordinate(place.longitude_deg, 'lon')}
                  </span>
                </li>
              ))}
              {typing && searched !== '' && options.length === 0 && (
                <li className="city-empty" role="presentation">
                  Ничего не найдено{countryPart?.trim() ? ` в стране «${countryPart.trim()}»` : ''}. Проверьте написание или введите координаты вручную.
                </li>
              )}
            </ul>
          )}
        </div>
      </div>
      {picked && (
        <p className="hint">
          Подставлены координаты {formatCoordinate(picked.latitude_deg, 'lat')} {formatCoordinate(picked.longitude_deg, 'lon')}
          {picked.elevation_m != null && `, высота города ${Math.round(picked.elevation_m)} м`}
        </p>
      )}
      {error && <p className="hint hint-error">{error}</p>}
      {!error && countries !== null && countries.length === 0 && (
        <p className="hint">База городов пуста: загрузите её командой <code>python -m app.infrastructure.catalog_import places</code>.</p>
      )}
    </div>
  )
}

/** Выбор геостационарного спутника из каталога; подставляет долготу позиции. */
export function SatellitePicker({
  label,
  onPick,
}: {
  label: string
  onPick: (longitude: string, satellite: SatelliteInfo) => void
}) {
  const [query, setQuery] = useState('')
  const [all, setAll] = useState(false)
  const [chosen, setChosen] = useState('')
  const [satellites, setSatellites] = useState<SatelliteInfo[]>([])
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    fetchSatellites(query, all)
      .then((list) => !cancelled && setSatellites(list))
      .catch((e) => !cancelled && setError(message(e)))
    return () => {
      cancelled = true
    }
  }, [query, all])

  const choose = (id: string) => {
    setChosen(id)
    const satellite = satellites.find((s) => String(s.id) === id)
    if (satellite) onPick(formatCoordinate(satellite.longitude_deg, 'lon'), satellite)
  }

  return (
    <div className="picker">
      <div className="picker-row">
        <label className="field">
          <span className="field-label">Поиск по названию</span>
          <input type="text" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="например, Yamal" />
        </label>
        <label className="field">
          <span className="field-label">{label}</span>
          <select value={chosen} onChange={(e) => choose(e.target.value)}>
            <option value="">— выбрать из списка ({satellites.length}) —</option>
            {satellites.map((s) => (
              <option key={s.id} value={s.id}>{formatSlot(s.longitude_deg)} — {s.name}{s.profile ? ' ●' : ''}</option>
            ))}
          </select>
        </label>
        <label className="check">
          <input type="checkbox" checked={all} onChange={(e) => setAll(e.target.checked)} />
          <span>и дрейфующие / с наклонной орбитой</span>
        </label>
      </div>
      {error && <p className="hint hint-error">{error}</p>}
      {satellites.some((s) => s.profile) && <p className="hint">● — параметры транспондера сохранены и подставятся</p>}
      {!error && satellites.length === 0 && query === '' && (
        <p className="hint">Каталог пуст: загрузите его командой <code>python -m app.infrastructure.catalog_import satellites</code>.</p>
      )}
    </div>
  )
}
