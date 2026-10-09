# SatCom

Калькулятор бюджета спутниковой линии: геометрия на эллипсоиде WGS84 (угол места, азимут, дальность), распространение по ITU-R (газы, дождь, облака, сцинтилляции — библиотека `itur`), шум неба от дождя на downlink, потери наведения и поляризации, усилитель с back-off, помехи (ширина и смещение помехи, соседние спутники по диаграммам направленности ITU-R S.465/S.580/S.731, кросс-поляризация и деполяризация в дожде), сквозной расчёт uplink + downlink через прозрачный транспондер (bent pipe). Геометрия, EIRP, потери на трассе (FSPL, атмосфера, дождь), G/T, C/N каждого участка и суммарный, Eb/N0, запас по линии. EIRP и G/T спутника в точке станции вводятся вручную; координаты вводятся с буквой полушария (`55.75N`, `60W`). Таблицы ModCod — ETSI EN 302 307-1.

## Запуск для разработки

Нужны Python 3.13 + Poetry и Node.js.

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
poetry run mypy               # типы (strict)
cd frontend && npm test && npm run build && npm run lint
```

## API

- `POST /api/v1/link-budget` — расчёт линии (тело — `LinkBudgetRequest`: `transmit_side`, `receive_side`, `satellite` (EIRP, G/T), `propagation`, `link_params`; см. `/docs`). Недопустимый сценарий (спутник за горизонтом, угол места < 5°) → `422` с понятным сообщением.
- `GET /api/v1/modcods` — ModCod стандарта DVB-S2.
- `GET /api/v1/modems` — каталог модемов; `GET /api/v1/modems/{id}/modcods` — ModCod и пороги конкретного модема (передаётся в расчёт как `link_params.modem_id`).
