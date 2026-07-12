# Aarambh — AI-Powered NEET Preparation Platform

A full-stack, adaptive AI tutor for India's NEET-UG medical entrance exam. It
maintains a longitudinal model of every student, teaches concepts grounded in
NCERT-aligned content with citations, generates and evaluates practice with
misconception + guess detection, schedules spaced revision, builds adaptive
daily plans, and predicts a calibrated NEET score — plus parent and admin
consoles.

This repository implements the product defined in `docs/` (PRD, System
Architecture, Database Schema) as a **modular monolith with clean architecture**
(FastAPI backend) and a **Next.js** frontend.

---

## Quick start (zero infrastructure — recommended)

Runs entirely on SQLite with a built-in deterministic AI provider. No Docker,
Postgres, or API keys required.

### 1. Backend (http://localhost:8000)

```bash
cd backend
pip install ".[dev]"          # or: pip install -r requirements
bash run_dev.sh               # seeds the DB, then serves the API
```

`run_dev.sh` sets `DATABASE_URL_OVERRIDE=sqlite+aiosqlite:///./aarambh.db` and
`AI_PROVIDER=mock`, seeds the NEET syllabus + question bank, and starts uvicorn.
API docs: http://localhost:8000/docs

### 2. Frontend (http://localhost:3000)

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000, register a student, and go through onboarding →
practice → tutor → dashboard. A demo admin account is seeded:

```
admin@aarambh.app  /  Admin1234
```

---

## Run with the full production data tier (Docker)

Brings up Postgres, Redis, Qdrant, Neo4j, MinIO, the API, a worker, and the
frontend (Phase 2 topology). The API seeds Postgres on startup.

```bash
docker compose -f infra/docker-compose.yml up --build
```

- Frontend: http://localhost:3000
- API: http://localhost:8000/docs

To use a real LLM instead of the mock provider, set in `backend/.env`:

```
AI_PROVIDER=openai
LITELLM_BASE_URL=https://api.openai.com/v1   # or your LiteLLM gateway
LLM_API_KEY=sk-...
```

Retrieval stays grounded either way — the model is instructed to answer only
from retrieved syllabus passages, and citations come from the retrieval result.

---

## What's implemented

**Backend modules** (each layered domain → application → infrastructure →
interface where applicable; boundaries enforced in CI by import-linter):

| Module             | Responsibility                                                                                                         |
| ------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| `auth`             | Register (student/parent/admin), JWT access + rotating refresh, RBAC guards, parent–student linking, mock tier upgrade |
| `student`          | Learning profile, onboarding, per-concept mastery read model                                                           |
| `progress`         | Syllabus coverage + per-subject progress rollup                                                                        |
| `content`          | Subject → Chapter → Concept → Objective browse; concept-graph mirror                                                   |
| `learning` (tutor) | Grounded, cited, mastery-adaptive doubt resolution with conversation memory                                            |
| `assessment`       | Adaptive practice selection, NEET-pattern mock tests, deterministic Evaluation Agent (misconception + guess detection) |
| `revision`         | SM-2 style spaced repetition (due queue, recall review)                                                                |
| `planner`          | Deterministic adaptive daily plan from exam countdown, weak areas, due revisions                                       |
| `analytics`        | Dashboard aggregates, error breakdown, mastery heatmap, calibrated predicted-score band                                |
| `notification`     | In-app notifications                                                                                                   |
| `parent`           | Read-only, privacy-scoped weekly oversight of linked children                                                          |
| `admin`            | AI-question generation → human review queue → approve/reject; platform stats                                           |
| `ai`               | Pluggable provider port (`mock` default, `openai` optional) + RAG-lite retrieval                                       |

The **student learning model** (`app/shared/learning_model.py`) is the shared
write spine: every attempt/review updates per-concept mastery, retention, the
spaced-repetition schedule, and the study streak.

**Frontend** (Next.js App Router + TypeScript + Tailwind + TanStack Query):
login/register, onboarding, dashboard, AI tutor chat, adaptive practice, mock
tests, revision, study planner, progress, syllabus browser, analytics, plus
parent and admin consoles.

---

## Design notes & deliberate scoping

- **SQLite + mock AI are a first-class dev/demo path**, added on top of the
  documented Postgres/LLM production design so the whole app runs and is
  verifiable with no external services. `app/db/types.py` makes the ORM models
  portable (native `UUID`/`CITEXT`/`JSONB` on Postgres, portable equivalents on
  SQLite). The `mock` provider is grounded-by-construction: tutor answers are
  composed only from retrieved syllabus content, and generated questions are
  review-gated variants of the curated bank — satisfying the PRD's
  "grounded, never fabricated" + human-QA-gate requirements without an LLM.
- **Seeded content is a curated NCERT-aligned slice** (Physics: Laws of Motion;
  Chemistry: Structure of Atom; Biology: Cell / Digestion) with a real question
  bank, misconceptions, prerequisite relations, and two mock tests — enough to
  exercise every feature end to end. It's structured so more chapters/questions
  drop in without code changes (`app/db/seed_data.py`).
- **Revision, planner, and score prediction are deterministic** (ADR-7): cheaper,
  explainable, and reliable; the LLM is reserved for teaching/generation.

---

## Verification

```bash
cd backend
export PYTHONPATH=.
ruff check app tests eval    # clean
lint-imports                 # 3 clean-architecture contracts KEPT
pytest                       # unit + fake-repo integration
# migration round-trip (portable: runs on SQLite and Postgres)
DATABASE_URL_OVERRIDE=sqlite+aiosqlite:///./ci.db alembic upgrade head \
  && alembic downgrade base && alembic upgrade head
python -m app.db.seed && python -m eval.run_eval   # AI evaluation regression gate
python -m scripts.smoke_test # full student+admin+parent journey over the real ASGI app
```

```bash
cd frontend
npx tsc --noEmit             # type-checks clean
```

The smoke test exercises: register → onboard → adaptive practice (with
evaluation) → tutor (grounded + cited) → feedback (👍/report) → revision review →
study plan → mock test → analytics/prediction (Biology /360) → notifications →
tier upgrade → admin generate+approve → admin feedback triage → parent oversight.

> **Beta status:** this is now a **Biology-only** validation build (see
> `docs/05-Biology-Beta-Plan.md` and `docs/06-Implementation-Status.md`). It adds
> prompt versioning, a versioned NCERT content pipeline, an AI evaluation harness,
> per-student misconception tracking, a feedback/accuracy loop, auth hardening,
> portable migrations, and AI cost/quality observability on top of the original
> full-syllabus foundation. Widen scope with `ENABLED_SUBJECTS` once Biology
> shows product-market fit.

---

## Repository layout

```
backend/
  app/
    core/        config, DI container, logging, errors, security, email, rate_limit, events
    db/          declarative base, portable types, ORM models, seed (+ NCERT ingestion)
    shared/      cross-cutting deps (incl. rate_limit guard), learning model
    modules/     auth student progress content learning assessment feedback
                 revision planner analytics notification parent admin ai
      ai/        provider port, mock + openai providers, prompts/ (versioned),
                 retrieval, ingestion, telemetry, cost
    workers/     background/worker entrypoint (same image as API — ADR-9)
  eval/          AI evaluation harness — golden dataset, metrics, runner
  migrations/    Alembic (portable baseline + full schema; round-trip verified)
  scripts/       smoke_test.py
  tests/         unit + integration
frontend/
  src/app/       App Router pages (auth, student, parent, admin surfaces)
  src/components/ Shell, UI primitives
  src/lib/       API client (auto token refresh), auth context
infra/           docker-compose (Postgres/Redis/Qdrant/Neo4j/MinIO + api/worker/frontend)
docs/            README index, PRD, architecture, schema, beta plan, status, biology-beta/
```

neet-personal-tutor-production.up.railway.app
