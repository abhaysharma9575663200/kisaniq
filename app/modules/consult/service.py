"""Expert consultation — book a request that routes to a KVK / agronomist.

The request (topic, crop, message, preferred mode) is saved and shown back to the
farmer with a status. Real-time video/voice calls need partner infra (Phase-3 B2B),
so those are marked coming; the booking + async Q&A is fully functional now.
"""

from sqlalchemy import select

from app.core.models import Consultation

TOPICS = ["Disease / pest", "Fertiliser / soil", "Irrigation", "Seed / variety",
          "Price / selling", "Government scheme", "Other"]


def create(session, farmer_id, name, phone, crop, topic, message, mode) -> dict:
    if not (message or "").strip():
        return {"ok": False, "error": "Please describe your question."}
    c = Consultation(
        farmer_id=farmer_id, name=(name or "Kisan").strip()[:80],
        phone=(phone or "").strip()[:20] or None, crop=(crop or "").strip()[:60] or None,
        topic=(topic or "Other").strip()[:120], message=message.strip(),
        mode=mode if mode in ("chat", "voice", "video") else "chat")
    session.add(c)
    session.commit()
    return {"ok": True, "id": c.id}


def for_farmer(session, farmer_id) -> list[Consultation]:
    if not farmer_id:
        return []
    return session.scalars(
        select(Consultation).where(Consultation.farmer_id == farmer_id)
        .order_by(Consultation.created_at.desc())).all()
