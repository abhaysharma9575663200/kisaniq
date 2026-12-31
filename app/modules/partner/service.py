"""Partner Portal — role-based B2B side of KisanIQ (mandi owners + factory owners).

Competitor-informed (eNAM mandi arrivals/price entry; Bijak/Ninjacart/DeHaat buyer
demand + market linkage), but with KisanIQ's edge: the data partners enter feeds the
farmer product — mandi-owner prices supplement AGMARKNET gaps, and factory demand is
shown to farmers as a buy-side signal next to the sell/wait forecast (sell WHEN and
TO WHOM).

Roles:
  * mandi_owner  — posts daily price (min/max/modal) + arrivals for their mandi.
  * factory_owner — posts demand: crop, quantity, buy-price, valid-till.
  * admin        — oversight (created manually / seeded, not self-registered).

Security: passwords are salted PBKDF2-HMAC-SHA256 (stdlib, no new dep). Every write is
recorded in audit_logs (who changed what) for trust + compliance.
"""

import hashlib
import hmac
import secrets
from datetime import date

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.models import (AuditLog, Crop, FactoryDemand, MandiPrice, Mandi,
                             Partner)

ROLES = ("mandi_owner", "factory_owner")   # self-registerable roles (admin is seeded)
PBKDF2_ROUNDS = 100_000


# --- passwords -----------------------------------------------------------------

def hash_password(pw: str) -> str:
    salt = secrets.token_hex(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()
    return f"pbkdf2${salt}${h}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        algo, salt, h = (stored or "").split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()
        return hmac.compare_digest(calc, h)
    except (ValueError, AttributeError):
        return False


# --- audit ---------------------------------------------------------------------

def _audit(session, partner: Partner, action: str, table: str, record_id, diff: dict) -> None:
    session.add(AuditLog(actor_type="partner", actor_id=partner.id, action=action,
                         table_name=table, record_id=record_id, diff=diff))


# --- auth ----------------------------------------------------------------------

def _norm_phone(phone: str) -> str:
    return (phone or "").strip().replace(" ", "").replace("-", "")


def register(session, name: str, phone: str, role: str, password: str,
             mandi_id: int | None) -> dict:
    """Create a partner account. Phone is identity (unique). Returns {ok, ...}."""
    name, phone = (name or "").strip(), _norm_phone(phone)
    digits = phone[1:] if phone.startswith("+") else phone
    if not name:
        return {"ok": False, "error": "Please enter your name."}
    if not digits.isdigit() or not (10 <= len(digits) <= 15):
        return {"ok": False, "error": "Please enter a valid phone number."}
    if role not in ROLES:
        return {"ok": False, "error": "Please choose a valid role."}
    if len(password or "") < 6:
        return {"ok": False, "error": "Password must be at least 6 characters."}
    if role == "mandi_owner" and not mandi_id:
        return {"ok": False, "error": "Mandi owners must select their mandi."}

    if session.scalar(select(Partner).where(Partner.phone == phone)):
        return {"ok": False, "error": "An account with this phone already exists — please log in."}

    partner = Partner(name=name, phone=phone, role=role,
                      password_hash=hash_password(password),
                      mandi_id=mandi_id if role == "mandi_owner" else None,
                      is_active=True)
    session.add(partner)
    session.flush()
    _audit(session, partner, "register", "partners", partner.id, {"role": role})
    session.commit()
    return {"ok": True, "partner_id": partner.id, "role": role}


def authenticate(session, phone: str, password: str) -> Partner | None:
    partner = session.scalar(select(Partner).where(Partner.phone == _norm_phone(phone)))
    if partner and partner.is_active and verify_password(password, partner.password_hash):
        return partner
    return None


def get_partner(session, partner_id: int | None) -> Partner | None:
    return session.get(Partner, partner_id) if partner_id else None


# --- reference data for forms --------------------------------------------------

def mandis(session) -> list[dict]:
    rows = session.scalars(select(Mandi).order_by(Mandi.name)).all()
    return [dict(id=m.id, name=m.name, district=m.district) for m in rows]


def crops(session) -> list[dict]:
    rows = session.scalars(select(Crop).order_by(Crop.name)).all()
    return [dict(id=c.id, name=c.name) for c in rows]


# --- mandi owner: price/arrivals ----------------------------------------------

def submit_mandi_price(session, partner: Partner, crop_id: int, price_date: date,
                       modal: float, min_price=None, max_price=None,
                       arrivals=None) -> dict:
    if partner.role != "mandi_owner" or not partner.mandi_id:
        return {"ok": False, "error": "Only mandi owners can post prices."}
    if not crop_id or not modal or modal <= 0:
        return {"ok": False, "error": "Enter a crop and a valid modal price."}

    dialect = session.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    values = dict(mandi_id=partner.mandi_id, crop_id=crop_id, partner_id=partner.id,
                  price_date=price_date, modal_price=float(modal),
                  min_price=float(min_price) if min_price else None,
                  max_price=float(max_price) if max_price else None,
                  arrivals_qtl=float(arrivals) if arrivals else None)
    stmt = insert(MandiPrice).values(**values).on_conflict_do_update(
        index_elements=["mandi_id", "crop_id", "price_date"],
        set_=dict(modal_price=values["modal_price"], min_price=values["min_price"],
                  max_price=values["max_price"], arrivals_qtl=values["arrivals_qtl"],
                  partner_id=partner.id))
    session.execute(stmt)
    _audit(session, partner, "upsert", "mandi_prices", None,
           {"crop_id": crop_id, "date": str(price_date), "modal": values["modal_price"]})
    session.commit()
    return {"ok": True}


def recent_mandi_prices(session, partner: Partner, limit: int = 12) -> list[dict]:
    if not partner.mandi_id:
        return []
    rows = session.execute(
        select(MandiPrice, Crop.name).join(Crop, MandiPrice.crop_id == Crop.id)
        .where(MandiPrice.mandi_id == partner.mandi_id)
        .order_by(MandiPrice.price_date.desc(), MandiPrice.id.desc()).limit(limit)).all()
    return [dict(crop=name, date=mp.price_date, modal=mp.modal_price,
                 min=mp.min_price, max=mp.max_price, arrivals=mp.arrivals_qtl)
            for mp, name in rows]


# --- factory owner: demand -----------------------------------------------------

def post_demand(session, partner: Partner, crop_id: int, quantity: float,
                buy_price: float, valid_till: date | None, notes: str) -> dict:
    if partner.role != "factory_owner":
        return {"ok": False, "error": "Only factory owners can post demand."}
    if not crop_id or not quantity or quantity <= 0 or not buy_price or buy_price <= 0:
        return {"ok": False, "error": "Enter a crop, quantity and a valid buy-price."}
    demand = FactoryDemand(partner_id=partner.id, crop_id=crop_id,
                           quantity_qtl=float(quantity), buy_price=float(buy_price),
                           valid_till=valid_till, notes=(notes or "").strip()[:500])
    session.add(demand)
    session.flush()
    _audit(session, partner, "insert", "factory_demand", demand.id,
           {"crop_id": crop_id, "qty": quantity, "buy_price": buy_price})
    session.commit()
    return {"ok": True}


def recent_demands(session, partner: Partner, limit: int = 12) -> list[dict]:
    rows = session.execute(
        select(FactoryDemand, Crop.name).join(Crop, FactoryDemand.crop_id == Crop.id)
        .where(FactoryDemand.partner_id == partner.id)
        .order_by(FactoryDemand.created_at.desc()).limit(limit)).all()
    return [dict(crop=name, qty=d.quantity_qtl, buy_price=d.buy_price,
                 valid_till=d.valid_till, notes=d.notes) for d, name in rows]


def active_demand(session, limit: int = 20) -> list[dict]:
    """Buy-side signal shown to farmers: open factory demand (not past valid_till)."""
    today = date.today()
    rows = session.execute(
        select(FactoryDemand, Crop.name, Partner.name)
        .join(Crop, FactoryDemand.crop_id == Crop.id)
        .join(Partner, FactoryDemand.partner_id == Partner.id)
        .where(Partner.is_active.is_(True))
        .order_by(FactoryDemand.created_at.desc()).limit(80)).all()
    out = []
    for d, crop_name, buyer in rows:
        if d.valid_till and d.valid_till < today:
            continue
        out.append(dict(crop=crop_name, buyer=buyer, qty=d.quantity_qtl,
                        buy_price=d.buy_price, valid_till=d.valid_till, notes=d.notes))
        if len(out) >= limit:
            break
    return out


# --- admin ---------------------------------------------------------------------

def admin_overview(session) -> dict:
    from sqlalchemy import func
    return dict(
        partners=session.scalar(select(func.count()).select_from(Partner)) or 0,
        mandi_owners=session.scalar(select(func.count()).select_from(Partner)
                                    .where(Partner.role == "mandi_owner")) or 0,
        factory_owners=session.scalar(select(func.count()).select_from(Partner)
                                      .where(Partner.role == "factory_owner")) or 0,
        mandi_price_rows=session.scalar(select(func.count()).select_from(MandiPrice)) or 0,
        demand_rows=session.scalar(select(func.count()).select_from(FactoryDemand)) or 0,
    )
