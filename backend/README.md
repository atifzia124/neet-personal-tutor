# Aarambh — Backend

Modular-monolith backend for the AI-powered NEET preparation platform.
Python · FastAPI · SQLAlchemy (async) · Alembic · Postgres · Redis · Qdrant · Neo4j.

See `../docs/` for the architecture and schema this implements.

## Layout

```
app/
  core/       config, logging, errors, security, database, DI container, event bus
  shared/     pagination, base repository, cross-module primitives
  db/         declarative base, mixins, ORM models
  modules/    feature modules, each layered domain/application/infrastructure/interface
  workers/    background worker entrypoint (same image as API)
migrations/   Alembic
tests/        unit + integration (fake-repo, DB-free)
```

Each module follows Clean Architecture: `domain` (pure business logic, no
frameworks) ← `application` (use-cases) ← `infrastructure` (SQLAlchemy, clients)
and `interface` (FastAPI). Boundaries are enforced by import-linter (`pyproject.toml`).

## Run locally

Full stack (API + Postgres + Redis + Qdrant + Neo4j + MinIO):

```bash
cp .env.example .env
docker compose -f ../infra/docker-compose.yml up
```

API only (deps already running):

```bash
pip install ".[dev]"
alembic upgrade head          # apply migrations
uvicorn app.main:app --reload
```

Docs at http://localhost:8000/docs · health at `/health` · readiness at `/ready`.

## Tests

```bash
pip install ".[dev]"
pytest                # unit + integration (no database required)
ruff check app tests  # lint
```

Integration tests inject in-memory fake repositories via FastAPI dependency
overrides, so the suite runs with no Postgres. A DB-backed suite (testcontainers)
is added in Phase 15.

## Status

Phase 4 (Backend Foundation) is complete: `core`, `shared`, identity + content
ORM models, initial migration, and the Content module wired end-to-end with
passing tests. Auth lands in Phase 5; remaining modules follow the same pattern.
