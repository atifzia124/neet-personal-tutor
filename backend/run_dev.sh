#!/usr/bin/env bash
# Dev runner. If a .env file exists it drives all config (DB, AI provider, key,
# secrets) — so your OpenAI key etc. are respected. If there is NO .env, fall
# back to zero-infrastructure defaults (SQLite + mock AI, no Docker required).
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -f .env ]]; then
  echo "→ No .env found — using zero-infra defaults (SQLite + mock AI)."
  export APP_ENV=${APP_ENV:-development}
  export JWT_SECRET_KEY=${JWT_SECRET_KEY:-dev-secret-change-me-32-bytes-xxxxxx}
  export DATABASE_URL_OVERRIDE=${DATABASE_URL_OVERRIDE:-sqlite+aiosqlite:///./aarambh.db}
  export AI_PROVIDER=${AI_PROVIDER:-mock}
fi
export PYTHONPATH=.

PYTHON_BIN=${PYTHON_BIN:-}
if [[ -z "$PYTHON_BIN" ]]; then
  if command -v python >/dev/null 2>&1; then
    PYTHON_BIN=python
  elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN=python3
  else
    echo "No Python interpreter found" >&2
    exit 1
  fi
fi

echo "→ Seeding database (idempotent)…"
"$PYTHON_BIN" -m app.db.seed

echo "→ Starting API at http://localhost:8000  (docs at /docs)"
exec "$PYTHON_BIN" -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
