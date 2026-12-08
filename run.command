#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

if [ ! -f ".venv-unix/bin/python" ]; then
  echo "Creating Python virtual environment (.venv-unix)..."
  python3 -m venv .venv-unix
  .venv-unix/bin/python -m pip install --upgrade pip
  .venv-unix/bin/python -m pip install -r backend/requirements.txt
fi

echo "Starting NSE Scanner at http://127.0.0.1:8000 ..."
if command -v open >/dev/null 2>&1; then
  (sleep 2 && open "http://127.0.0.1:8000") &
elif command -v xdg-open >/dev/null 2>&1; then
  (sleep 2 && xdg-open "http://127.0.0.1:8000") &
fi

exec .venv-unix/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
