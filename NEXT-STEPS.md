# Aarambh — Next Steps: Running on Realistic Data

This guide takes you from the current SQLite/mock demo to a realistic setup:
**Postgres for durable data, a real LLM for the tutor + question generation, an
LLM-generated question bank behind the human review gate, and seeded demo
students so every screen looks alive.**

Work through it top to bottom. Commands assume you're in the repo root:
`/Users/mdasif/Documents/Neet Personal Tutor`.

---

## 0. Immediate: fix the current 500 error

The crash (`no such column: concept_mastery.error_profile`) is schema drift — your
SQLite file predates a column that's now in the models. On the SQLite dev tier the
schema is built with `create_all`, which never alters an existing table, so an old
DB stays stale.

Stop the running server (Ctrl-C), then rebuild the dev DB fresh:

```bash
cd backend
rm -f aarambh.db
bash run_dev.sh          # re-seeds content on a correct schema, then serves
```

> Prefer to keep your current data? Instead run this one-liner (adds just the
> missing column, non-destructive), then restart:
> ```bash
> python -c "import sqlite3;c=sqlite3.connect('aarambh.db');c.execute('ALTER TABLE concept_mastery ADD COLUMN error_profile JSON');c.commit()"
> ```

Moving to Postgres (step 1) eliminates this class of drift for good, because
Alembic migrations then own the schema.

---

## 1. Move to Postgres (Docker)

The full data tier (Postgres, Redis, Qdrant, Neo4j, MinIO) is defined in
`infra/docker-compose.yml`. The `api` service now runs **`alembic upgrade head`**
before seeding, so migrations own the Postgres schema (I fixed a gap where it
seeded without migrating first).

**Option A — everything in Docker (simplest):**

```bash
cp backend/.env.example backend/.env          # if you don't have one yet
# In backend/.env, COMMENT OUT the SQLite override so Postgres is used:
#   # DATABASE_URL_OVERRIDE=sqlite+aiosqlite:///./aarambh.db

docker compose -f infra/docker-compose.yml up --build
```

- API → http://localhost:8000/docs
- Frontend → http://localhost:3000
- Postgres data persists in the `pgdata` volume across restarts.

**Option B — Postgres in Docker, app on your machine:**

```bash
docker compose -f infra/docker-compose.yml up -d postgres redis
cd backend
# ensure DATABASE_URL_OVERRIDE is unset/commented in .env, then:
export PYTHONPATH=.
alembic upgrade head        # create the schema
python -m app.db.seed       # load syllabus + question bank
uvicorn app.main:app --reload
```

**Whenever you change a model later** (the right way to avoid drift):

```bash
cd backend
alembic revision --autogenerate -m "describe your change"
alembic upgrade head
```

---

## 2. Turn on the real LLM (add your key when ready)

The provider is already wired with a safe fallback: the app uses the real LLM only
when `AI_PROVIDER=openai` **and** `LLM_API_KEY` is a real value — otherwise it falls
back to the deterministic mock and logs a warning telling you why. So you can flip
the switch now and drop the key in later.

In `backend/.env`:

```ini
AI_PROVIDER=openai
LITELLM_BASE_URL=https://api.openai.com/v1   # or your LiteLLM gateway URL
LLM_API_KEY=sk-...                           # paste when you have it
```

Restart the API. With a real key you get: genuine tutor answers (still grounded in
retrieved syllabus passages, still cited) and real AI question generation (step 3).
Until then, everything runs on the mock — nothing breaks.

Grounding is preserved either way: the model is instructed to answer only from
retrieved passages, and citations come from the retrieval result — so the tutor
can't fabricate content.

---

## 3. Build a real question bank via the LLM (with human review)

Content generation goes through an admin flow with a **human QA gate** — generated
questions land in `pending_review` and only appear to students after approval.

Demo admin login (seeded): **`admin@aarambh.app` / `Admin1234`**

Endpoints (see http://localhost:8000/docs, or drive from the admin console UI):

1. **Generate** — `POST /api/v1/admin/questions/generate`
   ```json
   { "concept_id": "<uuid>", "difficulty": "neet_level", "count": 5 }
   ```
   Creates 5 AI-generated questions in `pending_review`. (`difficulty` ∈
   `easy|medium|hard|neet_level`, `count` 1–10.)
2. **Review queue** — `GET /api/v1/admin/questions` — lists pending questions.
3. **Approve** — `POST /api/v1/admin/questions/{id}/approve` → status `approved`
   (now served in practice + mocks).
4. **Reject** — `POST /api/v1/admin/questions/{id}/reject`.

Get concept IDs to generate against from `GET /api/v1/content/subjects` →
`/content/subjects/{id}/chapters` → `/content/chapters/{id}/concepts`.

To scale the bank, loop `generate` across every concept and difficulty, then work
the review queue. (With the mock provider this still works — it produces
review-gated variants of the curated bank — but real content needs step 2's key.)

Widening beyond Biology later is a config change, not code: set `ENABLED_SUBJECTS`
and seed/generate Physics + Chemistry content.

---

## 4. Seed realistic demo students

`backend/scripts/seed_demo.py` creates five students with **three weeks of
backdated activity** — practice, mocks, a tutor chat, bookmarks and open notebook
mistakes — so dashboards, streaks, the weekly report card, the mastery heatmap and
score predictions all look real immediately. It's idempotent (re-running recreates
only the `@demo.aarambh.app` accounts) and writes through the same learning-model
spine the app uses, so the numbers are computed exactly as in real usage.

Run it **after** the content seed:

```bash
cd backend
export PYTHONPATH=.
# SQLite dev tier:
DATABASE_URL_OVERRIDE=sqlite+aiosqlite:///./aarambh.db python -m scripts.seed_demo
# Postgres (uses .env): 
python -m scripts.seed_demo
```

All demo logins use password **`Password123`**:

| Student | Email | Profile |
|---|---|---|
| Aditi Sharma | `aditi@demo.aarambh.app` | topper — high accuracy, 12-day streak, Plus |
| Rohan Verma | `rohan@demo.aarambh.app` | steady average student |
| Sneha Iyer | `sneha@demo.aarambh.app` | struggler — low accuracy, many mistakes |
| Vikram Nair | `vikram@demo.aarambh.app` | consistent dropper, Plus |
| Meera Joshi | `meera@demo.aarambh.app` | fresh starter — light activity |

Log in as Aditi to see full dashboards; as Sneha to see the weak-areas / error
notebook experience.

---

## 5. Verify everything

```bash
cd backend
export PYTHONPATH=.
ruff check app tests eval          # lint
pytest                             # 42 unit/integration tests
python -m scripts.smoke_test       # full student→admin→parent journey incl. notebook + weekly report
```

Frontend:

```bash
cd frontend
npx tsc --noEmit                   # type-check
```

---

## Recommended order

1. Fix the crash (step 0) — unblock now.
2. Bring up Postgres (step 1) — stop future drift.
3. Seed demo students (step 4) — instantly realistic UI to review.
4. Add the LLM key (step 2) + generate content (step 3) — when your key is ready.
