# Deploying KisanIQ

The whole app is one process (public site + admin + jobs). It ships as a Docker
image and needs one thing beside it: a Postgres database.

## What "production-ready" means here
- **Process manager:** `gunicorn` with `uvicorn` workers (see `Procfile` / `Dockerfile`).
- **Config:** everything via env vars (`.env.example`). Nothing secret in code.
- **DB:** SQLite locally; set `DATABASE_URL` to managed Postgres in prod.
- **Health check:** `GET /health` (used by every platform config below).
- **Hardening:** security headers + CSP, GZip, TrustedHost, non-root container,
  request IDs in logs, graceful HTML/JSON 404 & 500 pages, optional Sentry.

## Required env vars in production
| var | value |
|-----|-------|
| `ENVIRONMENT` | `production` |
| `DATABASE_URL` | `postgresql+psycopg://…` (managed Postgres) |
| `JWT_SECRET` | `python -c "import secrets;print(secrets.token_hex(32))"` |
| `ALLOWED_HOSTS` | your domain(s), e.g. `kisaniq.in,www.kisaniq.in` |
| `DATA_GOV_IN_API_KEY`, `ANTHROPIC_API_KEY` | your keys |
| `SENTRY_DSN` | optional, enables error monitoring |

## Option A — Render (one click via blueprint)
`render.yaml` defines the web service **and** a Postgres DB. Push to GitHub →
Render → *New → Blueprint* → pick the repo. `DATABASE_URL` and `JWT_SECRET` are
wired automatically; paste the API keys in the dashboard.

## Option B — Railway
`railway.json` points at the `Dockerfile`. `railway up`, add a Postgres plugin,
then set the env vars above. Health check path is already `/health`.

## Option C — Any Docker host / Fly.io
```bash
docker build -t kisaniq .
docker run -p 8000:8000 --env-file .env kisaniq
```

## Local run
```bash
uvicorn app.main:app --reload --port 8000   # dev, hot reload
```

## Database migrations (Alembic)
The database schema is versioned with Alembic — every change is a numbered script
under `migrations/versions/`, so you can evolve a live database **without losing data**.

- **Dev (local):** the app auto-creates tables on boot. Nothing to do.
- **Production:** the schema is owned by migrations. `alembic upgrade head` runs
  automatically on deploy — via `preDeployCommand` (Render) / `release:` (Procfile).
  For plain Docker or Railway it's the first line of `entrypoint.sh`.

Day-to-day workflow when you change a model in `app/core/models.py`:
```bash
alembic revision --autogenerate -m "add farmer email"   # writes a new migration
alembic upgrade head                                     # applies it locally
git add migrations/versions/ && git commit               # ship it; prod applies on deploy
```
Useful commands: `alembic current` (where am I), `alembic history` (all versions),
`alembic downgrade -1` (undo the last one).
