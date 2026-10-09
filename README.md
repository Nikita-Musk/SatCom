# SatCom

Калькулятор бюджета спутниковой линии: сквозной расчёт uplink + downlink через прозрачный транспондер (bent pipe). Геометрия, EIRP, потери на трассе (FSPL, атмосфера, дождь), G/T, C/N каждого участка и суммарный, Eb/N0, запас по линии. EIRP и G/T спутника в точке станции вводятся вручную; координаты вводятся с буквой полушария (`55.75N`, `60W`). Таблицы ModCod — ETSI EN 302 307-1.

## Запуск для разработки

Нужны Python 3.13 + Poetry и Node.js.

```bash
# 1. Бэкенд (FastAPI) — http://localhost:8000, документация API: /docs
poetry install
poetry run uvicorn app.main:app --reload

# 2. Фронтенд (React + Vite) — http://localhost:5173, в другом терминале
cd frontend
npm install
npm run dev
```

Фронтенд проксирует запросы `/api` на бэкенд (порт 8000), поэтому оба сервера должны быть запущены.

## Проверки

```bash
poetry run pytest          # тесты + покрытие
poetry run ruff check .    # линтер
poetry run mypy app        # типы
cd frontend && npm test && npm run build && npm run lint
```

## API

- `POST /api/v1/link-budget` — расчёт линии (тело — `LinkBudgetRequest`: `transmit_side`, `receive_side`, `satellite` (EIRP, G/T), `propagation`, `link_params`; см. `/docs`). Недопустимый сценарий (спутник за горизонтом, угол места < 5°) → `422` с понятным сообщением.
- `GET /api/v1/modcods` — список поддерживаемых ModCod DVB-S2.
