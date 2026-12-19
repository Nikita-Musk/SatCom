# SatCom

Калькулятор бюджета спутниковой линии: геометрия на эллипсоиде WGS84 (угол места, азимут, дальность), распространение по ITU-R (газы, дождь, облака, сцинтилляции — библиотека `itur`), шум неба от дождя на downlink, потери наведения и поляризации, усилитель с back-off, помехи (ширина и смещение помехи, соседние спутники по диаграммам направленности ITU-R S.465/S.580/S.731, кросс-поляризация и деполяризация в дожде), сквозной расчёт uplink + downlink через прозрачный транспондер (bent pipe). Геометрия, EIRP, потери на трассе (FSPL, атмосфера, дождь), G/T, C/N каждого участка и суммарный, Eb/N0, запас по линии. EIRP и G/T спутника в точке станции вводятся вручную; координаты вводятся с буквой полушария (`55.75N`, `60W`). Таблицы ModCod — ETSI EN 302 307-1.

## Запуск для разработки

Нужны Python 3.13 + Poetry и Node.js.

Одной командой (миграции БД, API и интерфейс с автоперезагрузкой, Ctrl+C останавливает оба; интернет нужен только для первой установки зависимостей):

```bash
./dev.sh
```

Или по отдельности:

```bash
# 1. Бэкенд (FastAPI) — http://localhost:8000, документация API: /docs
poetry install
poetry run alembic upgrade head          # создать таблицы (по умолчанию локальный SQLite в data/satcom.db)
poetry run uvicorn app.main:app --reload

# 2. Фронтенд (React + Vite) — http://localhost:5173, в другом терминале
cd frontend
npm install
npm run dev
```

Фронтенд проксирует запросы `/api` на бэкенд (порт 8000), поэтому оба сервера должны быть запущены.

## Возможности интерфейса

- **Бюджет линии** — отчёт в формате SatMaster Pro: две станции (uplink и downlink), транспондер (SFD, back-off, доля мощности), три случая погоды (Clear / Rain Up / Rain Dn), помехи по плотностям, итоговый запас, мощность HPA, использование транспондера. Скорость задаётся как информационная, символьная или занимаемая полоса. Мощность HPA и разбиение доступности можно подобрать автоматически или задать EIRP / мощность. Режим «Что подобрать» находит: минимальную мощность BUC, минимальный диаметр антенны uplink (при заданном BUC) или downlink, максимальную скорость, максимальную доступность. Вкладки Uplink и Downlink для ввода.
- **Быстрый расчёт** — упрощённый бюджет одной станции с вкладками Uplink и Downlink для ввода и результатов; экспорт результата в CSV (для Excel) и печать / сохранение в PDF средствами браузера.
- **Анализ** — перебор любого параметра с графиками запаса и C/N; сравнение всех ModCod (какая комбинация самая быстрая при нужном запасе); обратная задача (какой диаметр антенны, мощность или доступность дают заданный запас).
- **Сценарии** — сохранение и загрузка наборов параметров в базе, сравнение нескольких сценариев в одной таблице.

## База данных и модемы

БД выбирается переменными окружения: `DATABASE_URL`, иначе `POSTGRES_USER/PASSWORD/HOST/PORT/DB` (PostgreSQL, как в `docker-compose.yaml`), иначе локальный SQLite `data/satcom.db`. Миграции — Alembic (`alembic upgrade head`; в Docker выполняются при старте).

Модемы (со своими ModCod и порогами) загружаются из JSON-файлов; формат описан в `app/infrastructure/modem_import.py`:

```bash
poetry run python -m app.infrastructure.modem_import data/modems/uhp-200.json
```

Папка `data/` не попадает в git. Без выбранного модема используется стандарт DVB-S2 (ETSI EN 302 307-1, идеальные пороги).

## Проверки

```bash
poetry run pytest          # тесты + покрытие
poetry run ruff check .    # линтер
poetry run mypy            # типы (strict)
cd frontend && npm test && npm run build && npm run lint
```

Те же проверки гоняются в CI (`.github/workflows/ci.yml`) на каждый push и pull request.

Установить git-хуки (ruff + mypy перед каждым коммитом):

```bash
poetry install --with dev
poetry run pre-commit install
```

## Эксплуатация

- `GET /health` — версия приложения и доступность БД (`status: ok/degraded`).
- Логи — на stdout, уровень задаётся `LOG_LEVEL` (по умолчанию INFO).
- Версия приложения — `app/version.py` (синхронно с `pyproject.toml`), отдаётся в `/health` и в заголовке `/docs`.
- Источники всех формул — `docs/formulas.md` и docstring'и модулей.

## API

- `POST /api/v1/budget` — бюджет линии в формате SatMaster (подбор мощности, три случая погоды, отчёт целиком).
- `POST /api/v1/link-budget` — расчёт линии (тело — `LinkBudgetRequest`: `transmit_side`, `receive_side`, `satellite` (EIRP, G/T), `propagation`, `link_params`; см. `/docs`). Недопустимый сценарий (спутник за горизонтом, угол места < 5°) → `422` с понятным сообщением.
- `GET /api/v1/modcods` — ModCod стандарта DVB-S2.
- `GET/POST /api/v1/scenarios`, `GET/PUT/DELETE /api/v1/scenarios/{id}` — сохранённые сценарии (409 при совпадении названия).
- `POST /api/v1/analysis/sweep | modcods | solve | parameters` — перебор параметра, таблица ModCod, подбор значения под целевой запас.
- `GET /api/v1/modems` — каталог модемов; `GET /api/v1/modems/{id}/modcods` — ModCod и пороги конкретного модема (передаётся в расчёт как `link_params.modem_id`).
