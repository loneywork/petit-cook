#!/usr/bin/env bash
# Запуск petit-helper на Linux/macOS: при первом запуске создаёт окружение и ставит зависимости.
set -e
cd "$(dirname "$0")"
PY=${PYTHON:-python3}
if [ ! -x .venv/bin/python ]; then
  echo "Первый запуск: создаю окружение .venv и ставлю зависимости…"
  "$PY" -m venv .venv
  .venv/bin/python -m pip install --quiet --upgrade pip
  .venv/bin/python -m pip install --quiet -r requirements.txt
fi
exec .venv/bin/python app.py
