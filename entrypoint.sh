#!/bin/sh
# Container entrypoint: run DB migrations, then start the web server.
# Used by platforms without a separate release phase (plain Docker, Railway).
set -e

echo "==> Applying database migrations (alembic upgrade head)"
alembic upgrade head

echo "==> Starting KisanIQ web server"
exec gunicorn app.main:app \
    -k uvicorn.workers.UvicornWorker \
    -w "${WEB_CONCURRENCY:-4}" \
    -b "0.0.0.0:${PORT:-8000}" \
    --timeout 120 \
    --access-logfile - \
    --error-logfile -
