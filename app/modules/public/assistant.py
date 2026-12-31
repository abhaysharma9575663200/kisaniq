"""KisanIQ AI assistant — answers farmer questions grounded in LIVE forecast data.

Two paths, same contract as the advisory engine:
  * If ANTHROPIC_API_KEY is set, Claude answers in Hindi/Hinglish, but is given ONLY
    our real forecast rows as context and told never to invent a number.
  * Otherwise a rule-based responder recognises crop / mandi / sell-timing questions
    and answers straight from the live predictions — so the assistant is useful even
    with no API key, and never fabricates prices.

Weather / disease / marketplace questions get an honest 'coming soon' pointer.
"""

from app.modules.public import service

SUGGESTED = [
    "Should I sell my wheat now?",
    "Gohad me mustard ka bhav kya hai?",
    "Wheat ka daam badhega ya girega?",
    "How accurate are your forecasts?",
]

_VERDICT = {
    "SELL": "अभी बेचना बेहतर लग रहा है (Sell)",
    "WAIT": "थोड़ा रुक कर बेचने में फ़ायदा हो सकता है (Wait)",
    "HOLD": "भाव स्थिर है — अपनी सुविधा से बेचें (Hold)",
    "LOW_CONFIDENCE": "इस हफ़्ते signal कमज़ोर है (Low confidence)",
    "INSUFFICIENT_DATA": "अभी पर्याप्त data नहीं (Insufficient data)",
}


def _rows_context(rows) -> str:
    out = []
    for r in rows:
        if not r["price"]:
            continue
        out.append(f"{r['crop']} @ {r['mandi']} ({r['district']}): today Rs{r['price']:.0f}/qtl, "
                   f"7-day {r['decision']} ({r['move']:+.1f}%, range Rs{r['lo']:.0f}-{r['hi']:.0f}, "
                   f"confidence {int((r['conf'] or 0)*100)}%).")
    return "\n".join(out)


def _claude(question: str, ctx: str) -> str | None:
    try:
        from app.core.config import settings
        if not settings.anthropic_api_key:
            return None
        from anthropic import Anthropic
        client = Anthropic(api_key=settings.anthropic_api_key)
        sys = ("You are KisanIQ's helpful assistant for Indian farmers. Reply in simple, warm "
               "Hindi/Hinglish, 1-3 short sentences. For any price or sell/wait/hold answer, use ONLY "
               "the LIVE DATA below — never invent a number or a decision. Always end price advice with "
               "'yeh anumaan hai, guarantee nahi'. If asked about weather, disease detection, or "
               "marketplace, say those features are coming soon.\n\nLIVE DATA:\n" + (ctx or "(none)"))
        msg = client.messages.create(model="claude-haiku-4-5-20251001", max_tokens=320,
                                     system=sys, messages=[{"role": "user", "content": question}])
        return msg.content[0].text.strip()
    except Exception:
        return None


def _rule_based(q: str, rows: list) -> str:
    crop = None
    if any(w in q for w in ["wheat", "gehu", "gehun", "गेहू", "गेहूं"]):
        crop = "Wheat"
    if any(w in q for w in ["mustard", "sarson", "सरसो", "सरसों"]):
        crop = "Mustard"
    mandi = next((r for r in rows if r["mandi"].split()[0].lower() in q
                  or (r["district"] or "").lower() in q), None)
    sell_intent = any(w in q for w in ["sell", "bech", "becho", "sale", "when", "kab", "wait", "ruk", "hold", "bechu"])
    price_intent = any(w in q for w in ["price", "bhav", "bhaav", "rate", "daam", "kitna", "भाव", "दाम"])

    if crop or mandi or sell_intent or price_intent:
        matches = [r for r in rows if (crop is None or r["crop"] == crop)
                   and (mandi is None or r["mandi"] == mandi["mandi"]) and r["price"]]
        matches = matches or [r for r in rows if r["price"]]
        parts = []
        for r in matches[:3]:
            v = _VERDICT.get(r["decision"], r["decision"])
            parts.append(f"• {r['crop']} @ {r['mandi']}: आज ~Rs{r['price']:.0f}/qtl. "
                         f"7-din anumaan Rs{r['lo']:.0f}-{r['hi']:.0f} ({r['move']:+.1f}%), "
                         f"confidence {int((r['conf'] or 0)*100)}%. {v}")
        if parts:
            return "\n".join(parts) + "\n\nYeh anumaan hai, guarantee nahi."

    if any(w in q for w in ["weather", "mausam", "मौसम", "rain", "barish", "बारिश"]):
        return "मौसम की जानकारी (Weather) जल्द आ रही है। फ़िलहाल मैं आपको भाव और 'बेचें या रुकें' की सलाह दे सकता हूँ।"
    if any(w in q for w in ["disease", "rog", "bimari", "बीमारी", "keeda", "pest", "कीड़ा"]):
        return "फ़सल की बीमारी फ़ोटो से पहचानना जल्द आ रहा है। तब तक Plant Disease पेज देखें।"
    if any(w in q for w in ["accurate", "accuracy", "sahi", "bharosa", "trust", "सही", "भरोसा"]):
        return "हमारे model validation में ~70% directional accuracy और ~2% average price error दिखाते हैं। हर सलाह के साथ confidence भी मिलती है।"
    return ("नमस्ते! मैं KisanIQ का AI सहायक हूँ (beta)। Wheat/Mustard के भाव और 'अभी बेचें या रुकें' "
            "के बारे में पूछें। जैसे: \"Gohad me wheat bechu?\"")


def answer(question: str, session) -> dict:
    rows = service.live_prices(session)
    q = (question or "").lower().strip()
    if not q:
        return {"text": "नमस्ते! भाव या बेचने के बारे में कुछ भी पूछें।", "suggestions": SUGGESTED}
    text = _claude(question, _rows_context(rows)) or _rule_based(q, rows)
    return {"text": text, "suggestions": SUGGESTED}
