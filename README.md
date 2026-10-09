# SatCom

Калькулятор бюджета спутниковой линии (downlink, DVB-S2): геометрия, EIRP, потери на трассе (FSPL, атмосфера, дождь), G/T, C/N, Eb/N0 и запас по линии. Таблицы ModCod — ETSI EN 302 307-1.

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
cd frontend && npm run build && npm run lint
```

## API

- `POST /api/v1/link-budget` — расчёт линии (тело — `LinkBudgetRequest`, см. `/docs`). Недопустимый сценарий (спутник за горизонтом, угол места < 5°) → `422` с понятным сообщением.
- `GET /api/v1/modcods` — список поддерживаемых ModCod DVB-S2.
