# KisanIQ — production image. Slim Python base, non-root, gunicorn+uvicorn workers.
FROM python:3.12-slim AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# System deps: build tools for scientific wheels (prophet/xgboost) + libpq for psycopg.
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential libpq-dev curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps first for better layer caching.
COPY requirements.txt .
RUN pip install --upgrade pip && pip install -r requirements.txt

# App code.
COPY . .
RUN chmod +x entrypoint.sh

# Run as a non-root user.
RUN useradd --create-home --uid 10001 kisaniq && chown -R kisaniq:kisaniq /app
USER kisaniq

ENV ENVIRONMENT=production \
    PORT=8000

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:${PORT}/health || exit 1

# entrypoint.sh runs `alembic upgrade head`, then starts gunicorn on $PORT.
CMD ["./entrypoint.sh"]
