"""Partner Portal routes — the B2B side (mandi owners + factory owners).

Mounted at /partner. Separate password-based auth (partners aren't farmers): a signed
`kiq_partner` cookie carries the partner id. Reuses the public site's base.html design.
"""

from datetime import date
from pathlib import Path

from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core import security
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.limiter import limiter
from app.modules.partner import service

router = APIRouter()
# Reuse the public templates dir so partner pages extend the same base.html design.
templates = Jinja2Templates(directory=str(
    Path(__file__).resolve().parents[1] / "public" / "templates"))

COOKIE = "kiq_partner"
COOKIE_MAX_AGE = 60 * 60 * 24 * 30  # 30 days


def _secure() -> bool:
    return settings.is_production


def _current(request: Request, session):
    raw = security.unsign(request.cookies.get(COOKIE))
    return service.get_partner(session, int(raw)) if raw and raw.isdigit() else None


def _set_login(url: str, partner_id: int) -> RedirectResponse:
    resp = RedirectResponse(url=url, status_code=303)
    resp.set_cookie(COOKIE, security.sign(str(partner_id)), max_age=COOKIE_MAX_AGE,
                    httponly=True, samesite="lax", secure=_secure())
    return resp


# --- auth pages ----------------------------------------------------------------

@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    with SessionLocal() as session:
        if _current(request, session):
            return RedirectResponse(url="/partner/dashboard", status_code=303)
    return templates.TemplateResponse(request, "partner_login.html", {"mode": "login"})


@router.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    with SessionLocal() as session:
        return templates.TemplateResponse(request, "partner_register.html",
                                          {"mandis": service.mandis(session), "error": None})


@router.post("/register", response_class=HTMLResponse)
@limiter.limit("10/hour")
def register_submit(request: Request, name: str = Form(""), phone: str = Form(""),
                    role: str = Form(""), password: str = Form(""),
                    mandi_id: str = Form("")):
    with SessionLocal() as session:
        mid = int(mandi_id) if mandi_id.isdigit() else None
        res = service.register(session, name, phone, role, password, mid)
        if not res.get("ok"):
            return templates.TemplateResponse(request, "partner_register.html",
                {"mandis": service.mandis(session), "error": res["error"]}, status_code=400)
        return _set_login("/partner/dashboard", res["partner_id"])


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "partner_login.html", {"error": None})


@router.post("/login", response_class=HTMLResponse)
@limiter.limit("10/minute")
def login_submit(request: Request, phone: str = Form(""), password: str = Form("")):
    with SessionLocal() as session:
        partner = service.authenticate(session, phone, password)
        if not partner:
            return templates.TemplateResponse(request, "partner_login.html",
                {"error": "Wrong phone or password."}, status_code=401)
        return _set_login("/partner/dashboard", partner.id)


@router.get("/logout")
def logout():
    resp = RedirectResponse(url="/partner", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


# --- dashboard -----------------------------------------------------------------

@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    with SessionLocal() as session:
        partner = _current(request, session)
        if not partner:
            return RedirectResponse(url="/partner/login", status_code=303)
        ctx = {"partner": partner, "today": date.today().isoformat(),
               "crops": service.crops(session), "ok": request.query_params.get("ok")}
        if partner.role == "mandi_owner":
            ctx["prices"] = service.recent_mandi_prices(session, partner)
        elif partner.role == "factory_owner":
            ctx["demands"] = service.recent_demands(session, partner)
        elif partner.role == "admin":
            ctx["overview"] = service.admin_overview(session)
        return templates.TemplateResponse(request, "partner_dashboard.html", ctx)


@router.post("/price")
@limiter.limit("60/hour")
def submit_price(request: Request, crop_id: str = Form(""), price_date: str = Form(""),
                 modal: str = Form(""), min_price: str = Form(""),
                 max_price: str = Form(""), arrivals: str = Form("")):
    with SessionLocal() as session:
        partner = _current(request, session)
        if not partner:
            return RedirectResponse(url="/partner/login", status_code=303)
        try:
            pdate = date.fromisoformat(price_date) if price_date else date.today()
        except ValueError:
            pdate = date.today()
        num = lambda x: float(x) if x.replace(".", "", 1).isdigit() else None
        res = service.submit_mandi_price(
            session, partner, int(crop_id) if crop_id.isdigit() else 0, pdate,
            num(modal), num(min_price), num(max_price), num(arrivals))
        flag = "ok" if res.get("ok") else "err"
        return RedirectResponse(url=f"/partner/dashboard?ok={flag}", status_code=303)


@router.post("/demand")
@limiter.limit("60/hour")
def submit_demand(request: Request, crop_id: str = Form(""), quantity: str = Form(""),
                  buy_price: str = Form(""), valid_till: str = Form(""),
                  notes: str = Form("")):
    with SessionLocal() as session:
        partner = _current(request, session)
        if not partner:
            return RedirectResponse(url="/partner/login", status_code=303)
        try:
            vtill = date.fromisoformat(valid_till) if valid_till else None
        except ValueError:
            vtill = None
        num = lambda x: float(x) if x.replace(".", "", 1).isdigit() else None
        res = service.post_demand(
            session, partner, int(crop_id) if crop_id.isdigit() else 0,
            num(quantity), num(buy_price), vtill, notes)
        flag = "ok" if res.get("ok") else "err"
        return RedirectResponse(url=f"/partner/dashboard?ok={flag}", status_code=303)
