"""KisanIQ FastAPI app — the modular monolith entry point.

One process, one deploy: the public farmer website (server-rendered), the admin
dashboard, background jobs, and (later) the WhatsApp webhook all attach here.

Run locally:
    uvicorn app.main:app --reload --port 8000
Run in production (Linux, multi-worker):
    gunicorn app.main:app -k uvicorn.workers.UvicornWorker -w 4 -b 0.0.0.0:8000
Then open http://localhost:8000/  (admin at /admin, health at /health).
"""

from __future__ import annotations

import logging
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.templating import Jinja2Templates
from slowapi.errors import RateLimitExceeded
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.core.config import settings
from app.core.db import init_db
from app.core.limiter import limiter
from app.modules.admin.routes import router as admin_router
from app.modules.partner.routes import router as partner_router
from app.modules.public.routes import router as public_router

logger = logging.getLogger("kisaniq")
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)

_TEMPLATES = Jinja2Templates(
    directory=str(Path(__file__).parent / "modules" / "public" / "templates")
)


# --- Optional Sentry error monitoring (only if a DSN is configured) ----------
if settings.sentry_dsn:
    try:
        import sentry_sdk

        sentry_sdk.init(
            dsn=settings.sentry_dsn,
            environment=settings.environment,
            traces_sample_rate=0.1,
            send_default_pii=False,
        )
        logger.info("Sentry error monitoring enabled")
    except Exception as exc:  # pragma: no cover - monitoring is best-effort
        logger.warning("Sentry init failed: %s", exc)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # In development we create tables on boot for convenience. In production the
    # schema is owned by Alembic migrations (`alembic upgrade head`, run as a
    # release step) — so we don't let create_all() race with the migration.
    if settings.is_production:
        logger.info("Production mode: skipping create_all (Alembic owns the schema)")
    else:
        init_db()
    logger.info("KisanIQ started (env=%s)", settings.environment)
    yield
    # Shutdown hook reserved for closing pools / flushing jobs.
    logger.info("KisanIQ shutting down")


app = FastAPI(
    title="KisanIQ",
    version="1.0.0",
    description="India's AI decision engine for farmers.",
    lifespan=lifespan,
    # Hide interactive API docs in production; keep them in development.
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
)


# --- Rate limiting (slowapi) -------------------------------------------------
app.state.limiter = limiter


@app.exception_handler(RateLimitExceeded)
async def rate_limit_handler(request: Request, exc: RateLimitExceeded):
    if _wants_json(request):
        return JSONResponse(
            {"error": "rate_limited", "detail": "Too many requests. Please slow down."},
            status_code=429,
        )
    return HTMLResponse(
        "<h1>Too many requests</h1><p>Please wait a minute and try again.</p>",
        status_code=429,
    )


# --- Middleware (outermost first) --------------------------------------------

# Reject requests with a Host header we don't serve (basic host-spoofing guard).
if settings.allowed_hosts_list != ["*"]:
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=settings.allowed_hosts_list)

# Compress HTML/CSS/JSON responses over the wire.
app.add_middleware(GZipMiddleware, minimum_size=800)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Adds baseline security headers to every response.

    The Content-Security-Policy intentionally allows inline styles/scripts and
    Google Fonts because the site is server-rendered with inline CSS in base.html.
    """

    CSP = (
        "default-src 'self'; "
        "img-src 'self' data: https:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "script-src 'self' 'unsafe-inline'; "
        "connect-src 'self'; "
        "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )

    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault(
            "Permissions-Policy", "geolocation=(), microphone=(), camera=()"
        )
        response.headers.setdefault("Content-Security-Policy", self.CSP)
        if settings.is_production:
            response.headers.setdefault(
                "Strict-Transport-Security", "max-age=63072000; includeSubDomains"
            )
        return response


app.add_middleware(SecurityHeadersMiddleware)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Assigns a request id, times the request, and logs a structured line."""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", uuid.uuid4().hex[:12])
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            elapsed = (time.perf_counter() - start) * 1000
            logger.exception(
                "request_failed id=%s %s %s in %.1fms",
                request_id, request.method, request.url.path, elapsed,
            )
            raise
        elapsed = (time.perf_counter() - start) * 1000
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "id=%s %s %s -> %s in %.1fms",
            request_id, request.method, request.url.path, response.status_code, elapsed,
        )
        return response


app.add_middleware(RequestContextMiddleware)


# --- Graceful error handling -------------------------------------------------

def _wants_json(request: Request) -> bool:
    accept = request.headers.get("accept", "")
    return "application/json" in accept or request.url.path.startswith("/api")


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    if _wants_json(request):
        return JSONResponse({"error": "not_found", "path": request.url.path}, status_code=404)
    return _TEMPLATES.TemplateResponse(
        request, "notfound.html", {"slug": request.url.path.lstrip("/")}, status_code=404
    )


@app.exception_handler(Exception)
async def unhandled_error_handler(request: Request, exc: Exception):
    logger.exception("unhandled error on %s %s", request.method, request.url.path)
    if _wants_json(request):
        return JSONResponse({"error": "internal_error"}, status_code=500)
    try:
        return _TEMPLATES.TemplateResponse(request, "error.html", {}, status_code=500)
    except Exception:
        return HTMLResponse("<h1>Something went wrong</h1>", status_code=500)


# --- Routes ------------------------------------------------------------------

@app.get("/health", include_in_schema=False)
def health() -> dict:
    """Liveness/readiness probe for the platform load balancer."""
    return {"status": "ok", "service": "kisaniq", "version": app.version}


# Public website at / (anyone) — admin dashboard stays at /admin.
app.include_router(public_router, tags=["public"])
app.include_router(admin_router, prefix="/admin", tags=["admin"])
app.include_router(partner_router, prefix="/partner", tags=["partner"])
