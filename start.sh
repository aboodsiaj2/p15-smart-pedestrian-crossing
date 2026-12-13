#!/usr/bin/env sh
set -eu
cd "$(dirname "$0")"
PYTHON_BIN="${PYTHON_BIN:-python3}"
command -v "$PYTHON_BIN" >/dev/null 2>&1 || { echo 'Python 3.10+ is required.' >&2; exit 1; }
if [ ! -x .venv/bin/python ]; then "$PYTHON_BIN" -m venv .venv; fi
.venv/bin/python -m pip install -r requirements.txt
if [ ! -d frontend/node_modules ]; then (cd frontend && npm install); fi
(cd frontend && npm run build)
echo 'P15 dashboard: http://127.0.0.1:8000'
exec .venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
