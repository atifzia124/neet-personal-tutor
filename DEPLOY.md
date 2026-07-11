# Deploying Aarambh

The production stack, kept minimal and cheap:

- **Backend (FastAPI)** → Railway (Docker, always-on, ~$5/mo)
- **PostgreSQL** → Railway managed Postgres (automated backups)
- **Frontend (Next.js)** → Vercel (free)

The Phase-2 services (Redis, Qdrant, Neo4j, MinIO) are **not** needed: the app
uses an in-memory rate limiter and RAG-lite retrieval, and AI runs via OpenAI.

Estimated cost: **~$5–12/month** total + a few dollars of OpenAI usage.

---

## Before you start
- Push this repository to **GitHub** (Railway and Vercel deploy from it).
- Create free accounts: **railway.app**, **vercel.com**.
- Have your **OpenAI API key** ready.
- Generate a JWT secret: `openssl rand -hex 32`

---

## Part A — Backend + Postgres on Railway

1. **New Project → Deploy from GitHub repo** → pick this repo.
2. In the service **Settings → Root Directory**, set: `Application/backend`
   (Railway will detect `Dockerfile` and `railway.json` and use `scripts/start_prod.sh`,
   which runs migrations, seeds content, then serves on Railway's `$PORT`.)
3. **Add Postgres**: in the project, **New → Database → PostgreSQL**. Railway
   creates it and exposes `${{Postgres.DATABASE_URL}}`.
4. **Set the backend Variables** (from `backend/.env.production.example`):
   - `APP_ENV=production`, `LOG_JSON=true`
   - `JWT_SECRET_KEY=` (your `openssl rand -hex 32` value)
   - `DATABASE_URL_OVERRIDE=${{Postgres.DATABASE_URL}}`  ← reference the Postgres service
   - `AI_PROVIDER=openai`, `LITELLM_BASE_URL=https://api.openai.com/v1`, `LLM_API_KEY=sk-…`
   - `AUTH_AUTO_VERIFY=true` (open beta signup, no email server needed)
   - `CORS_ORIGINS=` (fill in after Part B, once you have the Vercel URL)
5. Deploy. When it's up, open the service URL + `/health` → should return `{"status":"ok"}`.
   Note this backend URL (e.g. `https://aarambh-backend.up.railway.app`).

The app auto-converts Railway's `postgres://` URL to the async driver, so you
paste it as-is.

---

## Part B — Frontend on Vercel

1. **Add New → Project** → import the same GitHub repo.
2. **Root Directory**: `Application/frontend`. Framework preset: **Next.js** (auto).
3. **Environment Variables**: add `BACKEND_URL=https://<your-railway-backend-url>`
   (from `frontend/.env.production.example`). The app proxies `/api/*` to this, so
   the browser only ever talks to your own Vercel domain.
4. Deploy. You'll get a URL like `https://aarambh.vercel.app`.

---

## Part C — Connect them

1. Back in Railway, set `CORS_ORIGINS=https://<your-vercel-url>` and redeploy the backend.
2. Open your Vercel URL, register a student, and go through onboarding → practice →
   tutor. The tutor should give live, cited answers (real `gpt-4o-mini`).

---

## Post-deploy checklist
- [ ] `/health` returns ok; backend logs show migrations ran and content seeded.
- [ ] Registration + login work; a practice question serves and evaluates.
- [ ] Tutor answers are grounded + cited (provider=openai in logs).
- [ ] Set an **OpenAI monthly budget cap** (platform.openai.com → Limits).
- [ ] Confirm HTTPS on both URLs (automatic on Railway + Vercel).
- [ ] `JWT_SECRET_KEY` is a strong random value, **not** committed to git.
- [ ] Once content is stable, set `SEED_ON_START=false` to speed up restarts.

## Notes
- **No demo students in prod** — `start_prod.sh` seeds only real content, not
  `seed_demo`. (Run `python -m scripts.seed_demo` locally only.)
- **Content updates**: the seeder is create-only. To change existing questions in
  prod, add a migration or a small data-update script — it won't overwrite on reseed.
- **Backups**: Railway Postgres includes automated backups; verify the retention
  in the database settings.
- **Scaling**: the in-memory rate limiter is fine for one instance. If you run
  multiple backend replicas later, switch to the Redis rate limiter.
