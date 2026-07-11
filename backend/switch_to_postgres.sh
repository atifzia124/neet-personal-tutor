#!/usr/bin/env bash
# One-command switch from the SQLite dev tier to durable PostgreSQL.
#
#   cd Application/backend
#   bash switch_to_postgres.sh
#
# It starts ONLY a Postgres container (the app keeps running locally with your
# live OpenAI tutor), points the app at it, runs migrations, and loads the
# enriched content + demo students. Your data then survives restarts/reseeds.
#
# Needs Docker Desktop running. Safe to re-run. To go back to SQLite, restore
# the backup it makes:  cp .env.bak.sqlite .env

set -euo pipefail
cd "$(dirname "$0")"                 # -> Application/backend
export PYTHONPATH=.
COMPOSE="../infra/docker-compose.yml"
PY="${PYTHON_BIN:-python}"; command -v "$PY" >/dev/null 2>&1 || PY="python3"

echo "============================================================"
echo " Switch to PostgreSQL (durable data)"
echo "============================================================"

# ---- 0. preconditions ----
if ! command -v docker >/dev/null 2>&1; then
  echo "❌ Docker is not installed. Install Docker Desktop, then re-run."; exit 1
fi
if ! docker info >/dev/null 2>&1; then
  echo "❌ Docker isn't running. Open Docker Desktop and wait for it to start, then re-run."; exit 1
fi
if docker compose version >/dev/null 2>&1; then DC="docker compose"; else DC="docker-compose"; fi

# ---- 1. start Postgres ----
echo
echo "Step 1/5  Starting the Postgres container…"
$DC -f "$COMPOSE" up -d postgres

echo "          waiting for Postgres to be ready…"
for i in $(seq 1 30); do
  if $DC -f "$COMPOSE" exec -T postgres pg_isready -U aarambh -q 2>/dev/null; then
    echo "          Postgres is ready."; break
  fi
  sleep 2
  [ "$i" -eq 30 ] && { echo "❌ Postgres didn't become ready in time."; exit 1; }
done

# ---- 2. point the app at Postgres (comment the SQLite override in .env) ----
echo
echo "Step 2/5  Pointing the app at Postgres (editing .env, backup saved)…"
if [ ! -f .env.bak.sqlite ]; then cp .env .env.bak.sqlite; fi
# comment any active SQLite override so config falls back to the POSTGRES_* vars
sed -i.tmp -E 's/^[[:space:]]*DATABASE_URL_OVERRIDE=sqlite.*/# &  (disabled by switch_to_postgres.sh)/' .env
rm -f .env.tmp
echo "          .env now uses PostgreSQL (backup: .env.bak.sqlite)"

# ---- 3. dependency check ----
echo
echo "Step 3/5  Checking the Postgres driver (asyncpg)…"
"$PY" -c "import asyncpg" 2>/dev/null || { echo "          installing asyncpg…"; "$PY" -m pip install -q asyncpg; }

# ---- 4. migrations (own the schema) ----
echo
echo "Step 4/5  Creating the schema with Alembic migrations…"
"$PY" -m alembic upgrade head

# ---- 5. load content + demo students ----
echo
echo "Step 5/5  Loading enriched content + demo students…"
"$PY" -m app.db.seed
"$PY" -m scripts.seed_demo

echo
echo "============================================================"
echo "✅ Now on PostgreSQL. Your data persists across restarts."
echo
echo "   Start the app as usual:   bash run_dev.sh"
echo "   Stop Postgres later:      $DC -f $COMPOSE stop postgres"
echo "   Revert to SQLite:         cp .env.bak.sqlite .env"
echo "============================================================"
