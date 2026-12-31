"""Public-facing data: live forecasts a visitor can see, and farmer sign-up."""

from sqlalchemy import select

from app.core.models import Farmer, FarmerSubscription, SupportedPair
from app.modules.admin import service as admin_service


def live_prices(session) -> list[dict]:
    """Farmer-friendly view of every active pair's latest price + t+7 decision."""
    rows = admin_service.get_pairs(session)
    out = []
    for r in rows:
        h7 = next((h for h in r["horizons"] if h["h"] == 7 and h["pred"]), None)
        out.append(dict(
            crop=r["crop"], mandi=r["mandi"], district=r["district"],
            price=r["price"], price_date=r["price_date"],
            decision=h7["pred"]["state"] if h7 else "—",
            move=h7["pred"]["move"] if h7 else None,
            lo=h7["pred"]["lo"] if h7 else None,
            hi=h7["pred"]["hi"] if h7 else None,
            conf=h7["pred"]["conf"] if h7 else None,
            target=h7["pred"]["target"] if h7 else None,
        ))
    return out


def kpis(session) -> dict:
    return admin_service.get_kpis(session)


def validate_phone(phone: str) -> dict:
    """Normalise + validate a phone number. Returns {ok, phone} or {ok: False, error}."""
    phone = (phone or "").strip().replace(" ", "").replace("-", "")
    digits = phone[1:] if phone.startswith("+") else phone
    if not digits.isdigit() or not (10 <= len(digits) <= 15):
        return {"ok": False, "error": "Please enter a valid phone number (10 digits)."}
    return {"ok": True, "phone": phone}


def get_farmer(session, farmer_id: int | None):
    return session.get(Farmer, farmer_id) if farmer_id else None


def get_farmer_by_phone(session, phone: str):
    return session.scalar(select(Farmer).where(Farmer.phone == (phone or "").strip()))


def register_farmer(session, phone: str, name: str | None, village: str | None,
                    district: str | None, language: str, source: str = "web") -> dict:
    """Create (or reactivate) a farmer by phone and subscribe them to active pairs.
    Phone is identity — idempotent, so re-submitting won't duplicate."""
    check = validate_phone(phone)
    if not check.get("ok"):
        return check
    phone = check["phone"]

    farmer = session.scalar(select(Farmer).where(Farmer.phone == phone))
    created = farmer is None
    if farmer is None:
        farmer = Farmer(phone=phone, source=source)
        session.add(farmer)
    farmer.name = name or farmer.name
    farmer.village = village or farmer.village
    farmer.district = district or farmer.district
    farmer.language = language or farmer.language
    farmer.is_active = True
    session.flush()

    # Auto-subscribe to every active pair (later: pick by the farmer's crops).
    active = session.scalars(
        select(SupportedPair).where(SupportedPair.is_active.is_(True))).all()
    subbed = 0
    for pair in active:
        exists = session.scalar(select(FarmerSubscription).where(
            FarmerSubscription.farmer_id == farmer.id,
            FarmerSubscription.pair_id == pair.id))
        if not exists:
            session.add(FarmerSubscription(farmer_id=farmer.id, pair_id=pair.id))
            subbed += 1
    session.commit()
    return {"ok": True, "created": created, "farmer_id": farmer.id,
            "subscriptions": subbed}
