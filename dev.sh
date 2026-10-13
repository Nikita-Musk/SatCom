#!/bin/bash
# Запуск разработки одной командой: ./dev.sh
# Применяет миграции БД, поднимает API (:8000) и интерфейс (:5173) с автоперезагрузкой; Ctrl+C останавливает оба.
# Интернет не нужен (кроме первой установки зависимостей).
set -e
cd "$(dirname "$0")"

if [ -x .venv/bin/uvicorn ]; then
  RUN=".venv/bin"
else
  RUN="poetry run"
fi

if [ ! -d frontend/node_modules ]; then
  echo "Устанавливаю зависимости интерфейса (один раз)..."
  (cd frontend && npm install)
fi

if [ -x .venv/bin/alembic ]; then .venv/bin/alembic upgrade head; else poetry run alembic upgrade head; fi

trap 'kill 0' EXIT INT TERM

if [ "$RUN" = ".venv/bin" ]; then
  .venv/bin/uvicorn app.main:app --reload &
else
  poetry run uvicorn app.main:app --reload &
fi
(cd frontend && npm run dev) &

echo
echo "Интерфейс: http://localhost:5173    API: http://localhost:8000/docs"
wait
