"""Community — farmer forum (posts + replies) and a static knowledge library.

Posts/replies persist per farmer. On first load we seed a few starter posts so the
forum isn't empty. The knowledge library is free static content (crop-wise how-tos).
"""

from sqlalchemy import func, select

from app.core.models import CommunityPost, CommunityReply

KIND_LABEL = {"question": "❓ Question", "tip": "💡 Tip", "success": "🏆 Success"}

KNOWLEDGE = [
    dict(title="Wheat: best time to sell", body="Watch the 7-day forecast — a DOWN call before harvest arrivals often means sell early. Store only if you have dry, pest-free space.", crop="Wheat"),
    dict(title="Mustard: avoid post-harvest moisture", body="Dry mustard to ~8% moisture before storage. Damp seed loses oil content and price. Bag in clean, ventilated space.", crop="Mustard"),
    dict(title="Soil Health Card: use it every cycle", body="Free govt soil test tells you exact NPK need — over-fertilising wastes money and hurts yield. Apply as the card advises.", crop="All"),
    dict(title="Cut transport losses", body="Compare mandis net of diesel + loading, not just signboard price. A farther mandi with a higher gross can net less.", crop="All"),
    dict(title="PM-KISAN: keep eKYC updated", body="Instalments stop if eKYC/Aadhaar-bank link lapses. Update at your CSC or pmkisan.gov.in to keep ₹6,000/yr coming.", crop="All"),
]

_SEEDED = False


def _seed(session) -> None:
    global _SEEDED
    if _SEEDED:
        return
    if session.scalar(select(func.count()).select_from(CommunityPost)) == 0:
        starters = [
            ("success", "Ramesh", "Waited 7 days, got ₹120/qtl more on wheat",
             "KisanIQ ne WAIT bola, maine ruk kar becha. Gohad mandi me bhaav chadh gaya. Dhanyavaad!"),
            ("question", "Sunita", "Mustard me pili patti — kya karu?",
             "Meri sarson ki kuch pattiyan pili ho rahi hain. Koi upay bataye?"),
            ("tip", "Mohan", "Subah jaldi mandi pahuncho",
             "Subah pahle tulai me achha bhaav aur kam line milti hai. Raat ko bharai kar lo."),
        ]
        for kind, name, title, body in starters:
            session.add(CommunityPost(farmer_id=None, author_name=name, kind=kind, title=title, body=body))
        session.commit()
    _SEEDED = True


def list_posts(session) -> list[dict]:
    _seed(session)
    posts = session.scalars(select(CommunityPost).order_by(CommunityPost.created_at.desc())).all()
    out = []
    for p in posts:
        n = session.scalar(select(func.count()).select_from(CommunityReply)
                           .where(CommunityReply.post_id == p.id)) or 0
        out.append(dict(id=p.id, kind=p.kind, label=KIND_LABEL.get(p.kind, p.kind),
                        title=p.title, body=p.body, author=p.author_name,
                        when=p.created_at, replies=n))
    return out


def get_post(session, post_id: int) -> dict | None:
    p = session.get(CommunityPost, post_id)
    if not p:
        return None
    replies = session.scalars(
        select(CommunityReply).where(CommunityReply.post_id == post_id)
        .order_by(CommunityReply.created_at)).all()
    return dict(id=p.id, kind=p.kind, label=KIND_LABEL.get(p.kind, p.kind), title=p.title,
                body=p.body, author=p.author_name, when=p.created_at,
                replies=[dict(author=r.author_name, body=r.body, when=r.created_at) for r in replies])


def create_post(session, farmer_id, author_name, kind, title, body) -> dict:
    if not (title or "").strip() or not (body or "").strip():
        return {"ok": False, "error": "Title and message are required."}
    if kind not in KIND_LABEL:
        kind = "question"
    p = CommunityPost(farmer_id=farmer_id, author_name=(author_name or "Kisan").strip()[:80],
                      kind=kind, title=title.strip()[:160], body=body.strip())
    session.add(p)
    session.commit()
    return {"ok": True, "post_id": p.id}


def add_reply(session, post_id, farmer_id, author_name, body) -> dict:
    if not (body or "").strip():
        return {"ok": False, "error": "Reply can't be empty."}
    if not session.get(CommunityPost, post_id):
        return {"ok": False, "error": "Post not found."}
    session.add(CommunityReply(post_id=post_id, farmer_id=farmer_id,
                              author_name=(author_name or "Kisan").strip()[:80], body=body.strip()))
    session.commit()
    return {"ok": True}
