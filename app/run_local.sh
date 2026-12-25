#!/usr/bin/env bash
# Start the assistant on http://127.0.0.1:8080 (POST /chat, GET /health, GET /).
set -euo pipefail
cd "$(dirname "$0")"
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=${PYTHON:-python3}; fi
exec "$PY" -m uvicorn main:app --host 127.0.0.1 --port "${PORT:-8080}" --workers 1 "$@"
