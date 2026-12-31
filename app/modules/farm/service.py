"""Farm management — fields + an expense/income ledger, per farmer.

Everything is scoped to the logged-in farmer (cookie). Pure DB CRUD + a summary
that rolls the ledger into total income, total expense and net profit — the number
a farmer actually cares about.
"""

from datetime import date, datetime

from sqlalchemy import func, select

from app.core.models import Field, LedgerEntry

EXPENSE_CATS = ["Seed", "Fertiliser", "Pesticide", "Labour", "Irrigation", "Transport", "Other"]
INCOME_CATS = ["Crop sale", "Subsidy", "Other"]


def _parse_date(s: str | None):
    if not s:
        return None
    try:
        return datetime.strptime(s.strip(), "%Y-%m-%d").date()
    except (ValueError, TypeError):
        return None


def list_fields(session, farmer_id: int) -> list[Field]:
    return session.scalars(
        select(Field).where(Field.farmer_id == farmer_id).order_by(Field.created_at.desc())).all()


def add_field(session, farmer_id: int, name: str, crop: str, area: str, sowing: str, notes: str) -> dict:
    if not (name or "").strip():
        return {"ok": False, "error": "Field name is required."}
    try:
        area_v = float(area) if area else None
    except ValueError:
        area_v = None
    f = Field(farmer_id=farmer_id, name=name.strip(), crop=(crop or "").strip() or None,
              area_acres=area_v, sowing_date=_parse_date(sowing), notes=(notes or "").strip() or None)
    session.add(f)
    session.commit()
    return {"ok": True, "field_id": f.id}


def add_ledger(session, farmer_id: int, kind: str, category: str, amount: str,
               entry_date: str, note: str, field_id: str = "") -> dict:
    try:
        amt = float(amount)
    except (ValueError, TypeError):
        return {"ok": False, "error": "Enter a valid amount."}
    if amt <= 0 or kind not in ("expense", "income"):
        return {"ok": False, "error": "Enter a valid amount and type."}
    fid = int(field_id) if (field_id or "").isdigit() else None
    # IDOR guard: only accept a field_id that actually belongs to this farmer.
    if fid is not None:
        owns = session.scalar(
            select(Field.id).where(Field.id == fid, Field.farmer_id == farmer_id))
        if owns is None:
            fid = None
    e = LedgerEntry(farmer_id=farmer_id, field_id=fid, kind=kind,
                    category=(category or "").strip() or None, amount=amt,
                    entry_date=_parse_date(entry_date) or date.today(),
                    note=(note or "").strip() or None)
    session.add(e)
    session.commit()
    return {"ok": True, "entry_id": e.id}


def ledger(session, farmer_id: int, limit: int = 50) -> list[LedgerEntry]:
    return session.scalars(
        select(LedgerEntry).where(LedgerEntry.farmer_id == farmer_id)
        .order_by(LedgerEntry.entry_date.desc(), LedgerEntry.id.desc()).limit(limit)).all()


def summary(session, farmer_id: int) -> dict:
    def total(kind):
        return session.scalar(
            select(func.coalesce(func.sum(LedgerEntry.amount), 0.0))
            .where(LedgerEntry.farmer_id == farmer_id, LedgerEntry.kind == kind)) or 0.0
    income = float(total("income"))
    expense = float(total("expense"))
    n_fields = session.scalar(
        select(func.count()).select_from(Field).where(Field.farmer_id == farmer_id)) or 0
    acres = session.scalar(
        select(func.coalesce(func.sum(Field.area_acres), 0.0)).where(Field.farmer_id == farmer_id)) or 0.0
    return dict(income=round(income), expense=round(expense), net=round(income - expense),
                fields=n_fields, acres=round(float(acres), 1))
