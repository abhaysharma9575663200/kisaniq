"""Admin dashboard routes (server-rendered, green/yellow)."""

from pathlib import Path

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.templating import Jinja2Templates

from app.core.authz import require_admin
from app.core.db import SessionLocal
from app.modules.admin import service

# Every route under /admin requires admin auth (fail closed in production).
router = APIRouter(dependencies=[Depends(require_admin)])
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    with SessionLocal() as session:
        ctx = dict(
            kpis=service.get_kpis(session),
            pairs=service.get_pairs(session),
            health=service.get_data_health(session),
        )
    return templates.TemplateResponse(request, "dashboard.html", ctx)


@router.get("/api/pairs", response_class=JSONResponse)
def api_pairs():
    """JSON feed of the same overview — handy for the future React app / debugging."""
    with SessionLocal() as session:
        return dict(kpis=service.get_kpis(session), pairs=service.get_pairs(session))
