"""Marketplace — a static agri-input catalog + a real produce buyer-seller board.

Input catalog is indicative reference pricing (no transactions yet — ordering is
Phase-3 partner work). The produce board is fully functional: farmers list produce,
everyone browses. Contact is peer-to-peer for now (phone shown), so no payment rails.
"""

from sqlalchemy import select

from app.core.models import ProduceListing

# Indicative input catalog (reference prices; ordering routes to partners later).
INPUTS = [
    dict(cat="Seeds", name="Wheat seed (HD-2967)", unit="per 40kg bag", price="₹1,100–1,400", note="Certified, high-yield"),
    dict(cat="Seeds", name="Mustard seed (Pusa Bold)", unit="per kg", price="₹90–130", note="Good oil content"),
    dict(cat="Fertiliser", name="Urea", unit="per 45kg bag", price="₹266 (subsidised)", note="Nitrogen"),
    dict(cat="Fertiliser", name="DAP", unit="per 50kg bag", price="₹1,350", note="Phosphorus + N"),
    dict(cat="Fertiliser", name="MOP (Potash)", unit="per 50kg bag", price="₹1,700", note="Potassium"),
    dict(cat="Crop protection", name="Neem oil (organic)", unit="per litre", price="₹350–500", note="Bio pesticide"),
    dict(cat="Crop protection", name="Sulphur WDG", unit="per kg", price="₹120–180", note="Fungicide"),
    dict(cat="Tools", name="Knapsack sprayer", unit="each", price="₹1,200–2,500", note="Manual/battery"),
]


def catalog() -> dict[str, list]:
    out: dict[str, list] = {}
    for i in INPUTS:
        out.setdefault(i["cat"], []).append(i)
    return out


def list_produce(session, limit: int = 40) -> list[ProduceListing]:
    return session.scalars(
        select(ProduceListing).where(ProduceListing.status == "open")
        .order_by(ProduceListing.created_at.desc()).limit(limit)).all()


def create_listing(session, farmer_id, seller_name, crop, quantity, price,
                   location, phone, note) -> dict:
    if not (crop or "").strip():
        return {"ok": False, "error": "Crop is required."}
    try:
        qty = float(quantity)
    except (ValueError, TypeError):
        return {"ok": False, "error": "Enter a valid quantity (quintals)."}
    if qty <= 0:
        return {"ok": False, "error": "Quantity must be positive."}
    try:
        price_v = float(price) if price else None
    except ValueError:
        price_v = None
    listing = ProduceListing(
        farmer_id=farmer_id, seller_name=(seller_name or "Kisan").strip()[:80],
        crop=crop.strip()[:60], quantity_qtl=qty, expected_price=price_v,
        location=(location or "").strip()[:120] or None,
        contact_phone=(phone or "").strip()[:20] or None,
        note=(note or "").strip()[:240] or None)
    session.add(listing)
    session.commit()
    return {"ok": True, "listing_id": listing.id}
