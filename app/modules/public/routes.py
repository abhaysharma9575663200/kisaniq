"""Public website routes — the site anyone can visit (not the admin dashboard)."""

import base64
import json
from pathlib import Path

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from fastapi.responses import PlainTextResponse

from sqlalchemy import delete

from app.core import security
from app.core.config import settings
from app.core.db import SessionLocal
from app.core.limiter import limiter
from app.core.models import (CommunityPost, CommunityReply, Consultation, Field,
                             FarmerSubscription, LedgerEntry, ProduceListing, UserEvent)
from app.modules.community import service as community_service
from app.modules.consult import service as consult_service
from app.modules.cropcal import service as cropcal_service
from app.modules.disease import analyze as disease_analyze
from app.modules.farm import service as farm_service
from app.modules.finance import calc as finance_calc
from app.modules.insights import service as insights_service
from app.modules.marketplace import service as marketplace_service
from app.modules.partner import service as partner_service
from app.modules.auth import otp
from app.modules.public import assistant, catalog, future, service, tools
from app.modules.research import service as research_service
from app.modules.schemes import data as schemes_data
from app.modules.soil import plan as soil_plan
from app.modules.weather import service as weather_service

router = APIRouter()
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))

COOKIE = "kiq_farmer"
COOKIE_MAX_AGE = 60 * 60 * 24 * 180  # 180 days

PENDING = "kiq_otp"                  # signed cookie holding mid-OTP-flow state
PENDING_MAX_AGE = 600               # 10 min — long enough to receive + type a code


def _secure_cookie() -> bool:
    # Send cookies only over HTTPS in production.
    return settings.is_production


def _set_login(url: str, farmer_id: int) -> RedirectResponse:
    resp = RedirectResponse(url=url, status_code=303)
    # Signed value — a tampered/forged cookie fails unsign() and is ignored.
    resp.set_cookie(COOKIE, security.sign(str(farmer_id)),
                    max_age=COOKIE_MAX_AGE, httponly=True, samesite="lax",
                    secure=_secure_cookie())
    resp.delete_cookie(PENDING)  # clear any half-finished OTP state
    return resp


def _set_pending(resp, data: dict) -> None:
    """Store signed mid-flow state (purpose/phone/registration draft) in a cookie.

    The signed JSON is base64url-encoded so the cookie value contains only
    URL-safe characters. Storing raw JSON breaks because the commas in it are
    cookie-pair separators — browsers/clients truncate the value and the
    signature check then fails ("session expired")."""
    signed = security.sign(json.dumps(data, separators=(",", ":")))
    token = base64.urlsafe_b64encode(signed.encode()).decode().rstrip("=")
    resp.set_cookie(PENDING, token, max_age=PENDING_MAX_AGE, httponly=True,
                    samesite="lax", secure=_secure_cookie())


def _get_pending(request: Request) -> dict | None:
    token = request.cookies.get(PENDING)
    if not token:
        return None
    try:
        padded = token + "=" * (-len(token) % 4)
        signed = base64.urlsafe_b64decode(padded.encode()).decode()
    except (ValueError, TypeError):
        return None
    raw = security.unsign(signed)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return None


def _cookie_farmer_id(request: Request) -> int | None:
    val = security.unsign(request.cookies.get(COOKIE))
    return int(val) if (val and val.isdigit()) else None


@router.get("/", response_class=HTMLResponse)
def home(request: Request):
    with SessionLocal() as session:
        ctx = dict(kpis=service.kpis(session), prices=service.live_prices(session),
                   counts=catalog.counts(), features=catalog.FEATURES)
    return templates.TemplateResponse(request, "home.html", ctx)


@router.get("/features", response_class=HTMLResponse)
def features(request: Request):
    ctx = dict(by_layer=catalog.by_layer(), labels=catalog.LAYER_LABELS,
               counts=catalog.counts())
    return templates.TemplateResponse(request, "features.html", ctx)


@router.get("/prices", response_class=HTMLResponse)
def prices(request: Request):
    with SessionLocal() as session:
        ctx = dict(prices=service.live_prices(session), kpis=service.kpis(session))
    return templates.TemplateResponse(request, "prices.html", ctx)


@router.get("/weather", response_class=HTMLResponse)
def weather_page(request: Request, q: str = ""):
    q = (q or "").strip()
    location = weather_service.search(q) if q else weather_service.get_location("Gohad")
    not_found = bool(q) and location is None
    return templates.TemplateResponse(request, "weather.html", {
        "location": location, "query": q, "not_found": not_found,
        "chips": list(weather_service.LOCATIONS.keys())})


@router.get("/disease", response_class=HTMLResponse)
def disease_page(request: Request):
    return templates.TemplateResponse(request, "disease.html", {"result": None, "crop": ""})


@router.post("/disease", response_class=HTMLResponse)
@limiter.limit("20/minute")
async def disease_scan(request: Request, photo: UploadFile = File(...), crop: str = Form("")):
    max_bytes = settings.max_upload_mb * 1024 * 1024
    # Guard against oversized uploads (memory DoS) — read at most max+1 bytes.
    data = await photo.read(max_bytes + 1)
    if len(data) > max_bytes:
        result = {"ok": False,
                  "error": f"Image too large (max {settings.max_upload_mb} MB). Please upload a smaller photo."}
    elif not data:
        result = {"ok": False, "error": "No photo received."}
    elif (photo.content_type or "").split("/")[0] != "image":
        result = {"ok": False, "error": "Please upload an image file (JPG or PNG)."}
    else:
        result = disease_analyze.analyze(data, crop)
    return templates.TemplateResponse(request, "disease.html", {"result": result, "crop": crop})


@router.get("/schemes", response_class=HTMLResponse)
def schemes_page(request: Request, land: float = 0, crop: str = ""):
    result = schemes_data.check_eligibility(land, crop) if land or crop else None
    return templates.TemplateResponse(request, "schemes.html",
                                      {"result": result, "land": land, "crop": crop})


@router.get("/schemes/{scheme_id}", response_class=HTMLResponse)
def scheme_detail(request: Request, scheme_id: str, land: float = 0, crop: str = ""):
    scheme = schemes_data.get_scheme(scheme_id)
    if scheme is None:
        return templates.TemplateResponse(request, "notfound.html",
                                          {"slug": f"schemes/{scheme_id}"}, status_code=404)
    # If the farmer arrived with their land/crop, tell them whether they likely qualify.
    eligible = schemes_data.is_eligible(scheme_id, land, crop) if (land or crop) else None
    return templates.TemplateResponse(request, "scheme.html",
                                      {"s": scheme, "eligible": eligible, "land": land, "crop": crop})


@router.get("/advisory", response_class=HTMLResponse)
def advisory_page(request: Request, crop: str = "", sowing: str = "", town: str = "Gohad"):
    crops = cropcal_service.list_crops()
    plan = None
    if crop:
        with SessionLocal() as session:
            plan = cropcal_service.advisory(crop, sowing, town, session=session)
    return templates.TemplateResponse(request, "advisory.html", {
        "crops": crops, "plan": plan, "crop": crop, "sowing": sowing, "town": town,
        "towns": list(weather_service.LOCATIONS.keys())})


@router.get("/soil", response_class=HTMLResponse)
def soil_page(request: Request, crop: str = "", acres: float = 1.0,
              n: str = "medium", p: str = "medium", k: str = "medium",
              ph: str = "neutral", oc: str = "medium", s: str = "medium"):
    result = soil_plan.plan(crop, acres, n, p, k, ph, oc, s) if crop else None
    return templates.TemplateResponse(request, "soil.html", {
        "result": result, "crops": soil_plan.crops(), "crop": crop, "acres": acres,
        "n": n, "p": p, "k": k, "ph": ph, "oc": oc, "s": s})


@router.get("/finance", response_class=HTMLResponse)
def finance_page(request: Request):
    with SessionLocal() as session:
        options = finance_calc.income_options(session)
    return templates.TemplateResponse(request, "finance.html", {"options": options, "income": None})


@router.post("/finance/income", response_class=JSONResponse)
def finance_income(pair: str = Form(...), quintals: float = Form(...)):
    with SessionLocal() as session:
        est = finance_calc.estimate_income(session, pair, quintals)
    return est or {"error": "Pick a crop and a valid quantity."}


def _current_farmer(request: Request, session):
    return service.get_farmer(session, _cookie_farmer_id(request))


# ---- Farm management ----
@router.get("/farm", response_class=HTMLResponse)
def farm_page(request: Request):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        ctx = {"farmer": farmer, "fields": [], "ledger": [], "summary": None,
               "expense_cats": farm_service.EXPENSE_CATS, "income_cats": farm_service.INCOME_CATS}
        if farmer:
            ctx["fields"] = farm_service.list_fields(session, farmer.id)
            ctx["ledger"] = farm_service.ledger(session, farmer.id)
            ctx["summary"] = farm_service.summary(session, farmer.id)
    return templates.TemplateResponse(request, "farm.html", ctx)


@router.post("/farm/field")
def farm_add_field(request: Request, name: str = Form(...), crop: str = Form(""),
                   area: str = Form(""), sowing: str = Form(""), notes: str = Form("")):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        if farmer:
            farm_service.add_field(session, farmer.id, name, crop, area, sowing, notes)
    return RedirectResponse(url="/farm", status_code=303)


@router.post("/farm/ledger")
def farm_add_ledger(request: Request, kind: str = Form(...), category: str = Form(""),
                    amount: str = Form(...), entry_date: str = Form(""),
                    note: str = Form(""), field_id: str = Form("")):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        if farmer:
            farm_service.add_ledger(session, farmer.id, kind, category, amount, entry_date, note, field_id)
    return RedirectResponse(url="/farm", status_code=303)


# ---- Community ----
@router.get("/community", response_class=HTMLResponse)
def community_page(request: Request):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        ctx = {"farmer": farmer, "posts": community_service.list_posts(session),
               "knowledge": community_service.KNOWLEDGE}
    return templates.TemplateResponse(request, "community.html", ctx)


@router.post("/community/post")
def community_new_post(request: Request, kind: str = Form("question"),
                       title: str = Form(...), body: str = Form(...)):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        author = farmer.name if (farmer and farmer.name) else "Kisan"
        community_service.create_post(session, farmer.id if farmer else None, author, kind, title, body)
    return RedirectResponse(url="/community", status_code=303)


@router.get("/community/post/{post_id}", response_class=HTMLResponse)
def community_post(request: Request, post_id: int):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        post = community_service.get_post(session, post_id)
    if post is None:
        return templates.TemplateResponse(request, "notfound.html", {"slug": f"post/{post_id}"}, status_code=404)
    return templates.TemplateResponse(request, "post.html", {"post": post, "farmer": farmer})


@router.post("/community/post/{post_id}/reply")
def community_reply(request: Request, post_id: int, body: str = Form(...)):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        author = farmer.name if (farmer and farmer.name) else "Kisan"
        community_service.add_reply(session, post_id, farmer.id if farmer else None, author, body)
    return RedirectResponse(url=f"/community/post/{post_id}", status_code=303)


# ---- Phase 3: Marketplace ----
@router.get("/marketplace", response_class=HTMLResponse)
def marketplace_page(request: Request):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        ctx = {"farmer": farmer, "catalog": marketplace_service.catalog(),
               "listings": marketplace_service.list_produce(session),
               "buyers": partner_service.active_demand(session)}
    return templates.TemplateResponse(request, "marketplace.html", ctx)


@router.post("/marketplace/sell")
def marketplace_sell(request: Request, crop: str = Form(...), quantity: str = Form(...),
                     price: str = Form(""), location: str = Form(""),
                     phone: str = Form(""), note: str = Form("")):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        name = farmer.name if (farmer and farmer.name) else "Kisan"
        ph = phone or (farmer.phone if farmer else "")
        marketplace_service.create_listing(session, farmer.id if farmer else None,
                                            name, crop, quantity, price, location, ph, note)
    return RedirectResponse(url="/marketplace", status_code=303)


# ---- Phase 3: Expert consultation ----
@router.get("/consult", response_class=HTMLResponse)
def consult_page(request: Request):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        ctx = {"farmer": farmer, "topics": consult_service.TOPICS,
               "mine": consult_service.for_farmer(session, farmer.id if farmer else None)}
    return templates.TemplateResponse(request, "consult.html", ctx)


@router.post("/consult")
def consult_submit(request: Request, topic: str = Form(...), crop: str = Form(""),
                   message: str = Form(...), mode: str = Form("chat"),
                   name: str = Form(""), phone: str = Form("")):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        nm = name or (farmer.name if farmer else "Kisan")
        ph = phone or (farmer.phone if farmer else "")
        consult_service.create(session, farmer.id if farmer else None, nm, ph, crop, topic, message, mode)
    return RedirectResponse(url="/consult", status_code=303)


# ---- Phase 3: Research portal ----
@router.get("/research", response_class=HTMLResponse)
def research_page(request: Request):
    with SessionLocal() as session:
        ctx = {"overview": research_service.overview(session),
               "trends": research_service.pair_trends(session),
               "accuracy": research_service.accuracy_rows(session)}
    return templates.TemplateResponse(request, "research.html", ctx)


@router.get("/research/download/prices.csv", response_class=PlainTextResponse)
def research_prices_csv():
    with SessionLocal() as session:
        data = research_service.prices_csv(session)
    return PlainTextResponse(data, headers={"Content-Disposition": "attachment; filename=kisaniq_prices.csv"})


@router.get("/research/download/predictions.csv", response_class=PlainTextResponse)
def research_predictions_csv():
    with SessionLocal() as session:
        data = research_service.predictions_csv(session)
    return PlainTextResponse(data, headers={"Content-Disposition": "attachment; filename=kisaniq_predictions.csv"})


# ---- Phase 4: Predictive Insights ----
@router.get("/insights", response_class=HTMLResponse)
def insights_page(request: Request):
    with SessionLocal() as session:
        ctx = {"data": insights_service.compute(session)}
    return templates.TemplateResponse(request, "insights.html", ctx)


@router.get("/tool/{slug}", response_class=HTMLResponse)
def tool_page(request: Request, slug: str):
    ctx = tools.tool_context(slug)
    if ctx is None:
        return templates.TemplateResponse(request, "notfound.html", {"slug": slug}, status_code=404)
    return templates.TemplateResponse(request, "tool.html", {"t": ctx})


@router.get("/help", response_class=HTMLResponse)
def help_page(request: Request):
    return templates.TemplateResponse(request, "help.html", {})


@router.get("/register", response_class=HTMLResponse)
def register_form(request: Request):
    return templates.TemplateResponse(request, "register.html", {"result": None})


@router.post("/register")
@limiter.limit("10/minute")
def register_submit(request: Request, phone: str = Form(...), name: str = Form(""),
                    village: str = Form(""), district: str = Form(""),
                    language: str = Form("hindi"), role: str = Form("farmer"),
                    consent: str = Form("")):
    # DPDP: explicit, informed consent is required before we store personal data.
    if consent not in ("on", "yes", "true", "1"):
        return templates.TemplateResponse(request, "register.html",
            {"result": {"ok": False, "error": "Please tick the consent box to continue (required by law)."}})

    # Validate the phone up front (same rule the account uses), but DON'T create the
    # account yet — the farmer must verify the number by OTP first (anti-spam).
    check = service.validate_phone(phone)
    if not check.get("ok"):
        return templates.TemplateResponse(request, "register.html", {"result": check})
    phone = check["phone"]

    with SessionLocal() as session:
        otp_res = otp.request_code(session, phone, purpose="register")
    if not otp_res.get("ok"):
        return templates.TemplateResponse(request, "register.html", {"result": otp_res})

    draft = {"purpose": "register", "phone": phone, "name": name, "village": village,
             "district": district, "language": language}
    resp = templates.TemplateResponse(request, "verify.html", {
        "phone": phone, "purpose": "register", "dev_code": otp_res.get("dev_code"), "error": None})
    _set_pending(resp, draft)
    return resp


@router.get("/verify", response_class=HTMLResponse)
def verify_form(request: Request):
    pending = _get_pending(request)
    if not pending:
        return RedirectResponse(url="/login", status_code=303)
    return templates.TemplateResponse(request, "verify.html", {
        "phone": pending["phone"], "purpose": pending["purpose"], "dev_code": None, "error": None})


@router.post("/verify")
@limiter.limit("15/minute")
def verify_submit(request: Request, code: str = Form(...)):
    pending = _get_pending(request)
    if not pending:
        return templates.TemplateResponse(request, "login.html",
            {"error": "Your session expired. Please start again."})
    phone, purpose = pending["phone"], pending.get("purpose", "login")

    with SessionLocal() as session:
        res = otp.verify_code(session, phone, code)
        if not res.get("ok"):
            return templates.TemplateResponse(request, "verify.html",
                {"phone": phone, "purpose": purpose, "dev_code": None, "error": res["error"]})

        if purpose == "register":
            result = service.register_farmer(session, phone, pending.get("name"),
                                             pending.get("village"), pending.get("district"),
                                             pending.get("language") or "hindi")
            if not result.get("ok"):
                return templates.TemplateResponse(request, "register.html", {"result": result})
            # Record consent as an auditable event (DPDP accountability).
            session.add(UserEvent(farmer_id=result["farmer_id"], event_type="dpdp_consent",
                                  payload={"policy": "v1", "purpose": "advisory_delivery"}))
            session.commit()
            return _set_login("/dashboard?welcome=1", result["farmer_id"])

        # login
        farmer = service.get_farmer_by_phone(session, phone)
        if farmer is None:
            return templates.TemplateResponse(request, "login.html",
                {"error": "This number isn't registered yet — please register first."})
        return _set_login("/dashboard", farmer.id)


@router.get("/privacy", response_class=HTMLResponse)
def privacy_page(request: Request):
    return templates.TemplateResponse(request, "privacy.html", {})


@router.post("/account/delete")
def account_delete(request: Request):
    """DPDP right to erasure — delete the farmer and all their personal data."""
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        if farmer:
            fid = farmer.id
            session.execute(delete(LedgerEntry).where(LedgerEntry.farmer_id == fid))
            session.execute(delete(Field).where(Field.farmer_id == fid))
            session.execute(delete(CommunityReply).where(CommunityReply.farmer_id == fid))
            session.execute(delete(CommunityPost).where(CommunityPost.farmer_id == fid))
            session.execute(delete(ProduceListing).where(ProduceListing.farmer_id == fid))
            session.execute(delete(Consultation).where(Consultation.farmer_id == fid))
            session.execute(delete(UserEvent).where(UserEvent.farmer_id == fid))
            session.execute(delete(FarmerSubscription).where(FarmerSubscription.farmer_id == fid))
            session.delete(farmer)
            session.commit()
    resp = RedirectResponse(url="/?deleted=1", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@router.get("/login", response_class=HTMLResponse)
def login_form(request: Request):
    return templates.TemplateResponse(request, "login.html", {"error": None})


@router.post("/login")
@limiter.limit("10/minute")
def login_submit(request: Request, phone: str = Form(...)):
    check = service.validate_phone(phone)
    if not check.get("ok"):
        return templates.TemplateResponse(request, "login.html", {"error": check["error"]})
    phone = check["phone"]

    with SessionLocal() as session:
        farmer = service.get_farmer_by_phone(session, phone)
        if farmer is None:
            return templates.TemplateResponse(request, "login.html",
                {"error": "This number isn't registered yet — please register first."})
        otp_res = otp.request_code(session, phone, purpose="login")
    if not otp_res.get("ok"):
        return templates.TemplateResponse(request, "login.html", {"error": otp_res["error"]})

    resp = templates.TemplateResponse(request, "verify.html", {
        "phone": phone, "purpose": "login", "dev_code": otp_res.get("dev_code"), "error": None})
    _set_pending(resp, {"purpose": "login", "phone": phone})
    return resp


@router.get("/logout")
def logout():
    resp = RedirectResponse(url="/", status_code=303)
    resp.delete_cookie(COOKIE)
    return resp


@router.get("/dashboard", response_class=HTMLResponse)
def dashboard(request: Request):
    with SessionLocal() as session:
        farmer = _current_farmer(request, session)
        ctx = dict(farmer=farmer, prices=service.live_prices(session),
                   kpis=service.kpis(session), welcome=request.query_params.get("welcome"))
    return templates.TemplateResponse(request, "farmer_dashboard.html", ctx)


@router.get("/assistant", response_class=HTMLResponse)
def assistant_page(request: Request):
    return templates.TemplateResponse(request, "assistant.html", {"suggestions": assistant.SUGGESTED})


@router.post("/assistant/ask", response_class=JSONResponse)
@limiter.limit("15/minute")
def assistant_ask(request: Request, q: str = Form(...)):
    # Cap length so a huge prompt can't run up LLM cost or memory.
    q = (q or "")[: settings.max_question_chars]
    with SessionLocal() as session:
        return assistant.answer(q, session)


# --- Future-integration stubs: real routes, 'planned' responses (see future.py) ---
@router.get("/api/future/{key}", response_class=JSONResponse)
def future_hook(key: str):
    resp = future.call_hook(key)
    if resp is None:
        return JSONResponse({"status": "unknown_feature", "key": key}, status_code=404)
    return resp
