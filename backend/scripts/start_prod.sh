#!/usr/bin/env bash
# Production start: run migrations, seed content (idempotent), then serve on $PORT.
# Used as the container start command on Railway/Render/Fly.
set -euo pipefail
cd "$(dirname "$0")/.."            # -> app root (/app in the image)
export PYTHONPATH=.

echo "→ Applying database migrations…"
alembic upgrade head

if [ "${SEED_ON_START:-true}" = "true" ]; then
  echo "→ Seeding content (idempotent; skips anything already present)…"
  python -m app.db.seed
fi

echo "→ Starting API on port ${PORT:-8000}…"
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
