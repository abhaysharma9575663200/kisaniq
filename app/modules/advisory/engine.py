"""Advisory engine — turn a forecast into a farmer decision, then word it.

Two strictly separated responsibilities (Blueprint §5 "Claude Contract"):
  1. decide()  — a deterministic THRESHOLD RULE owns the SELL/WAIT/HOLD call and all
                 numbers. No LLM touches the decision or the price.
  2. word()    — phrases the already-made decision in Hindi/Hinglish. Claude (if a key
                 is set) only rewords a hedged template; it never invents a number or
                 flips the decision. Without a key we fall back to the template verbatim.

Decision states: SELL | WAIT | HOLD | LOW_CONFIDENCE | INSUFFICIENT_DATA.
The farmer never sees a bare price — always range + confidence + expected move.
"""

from dataclasses import dataclass

# Thresholds (Rs/quintal world, staples). Tunable per crop later.
RISE_PCT = 2.0          # predicted +2% or more over horizon -> WAIT (hold for more)
DROP_PCT = -2.0         # predicted -2% or worse           -> SELL (before it falls)
MIN_CONFIDENCE = 0.55   # directional accuracy below this  -> LOW_CONFIDENCE
MIN_HISTORY_DAYS = 90   # thinner history than this        -> INSUFFICIENT_DATA


@dataclass
class Decision:
    state: str
    expected_move_pct: float
    confidence: float
    headline_en: str
    detail: dict


def decide(current_price: float, predicted_modal: float, predicted_min: float,
           predicted_max: float, confidence: float, horizon_days: int,
           history_days: int) -> Decision:
    move = (predicted_modal - current_price) / current_price * 100 if current_price else 0.0
    detail = dict(current=round(current_price), predicted=round(predicted_modal),
                  band=(round(predicted_min), round(predicted_max)),
                  horizon=horizon_days, confidence=round(confidence, 2),
                  move_pct=round(move, 1))

    if history_days < MIN_HISTORY_DAYS:
        return Decision("INSUFFICIENT_DATA", move, confidence,
                        "Not enough price history yet to advise.", detail)
    if confidence < MIN_CONFIDENCE:
        return Decision("LOW_CONFIDENCE", move, confidence,
                        "Signal is weak this week — no strong call.", detail)
    if move >= RISE_PCT:
        return Decision("WAIT", move, confidence,
                        f"Price likely to rise ~{move:.0f}% in {horizon_days} days — consider waiting.",
                        detail)
    if move <= DROP_PCT:
        return Decision("SELL", move, confidence,
                        f"Price likely to fall ~{abs(move):.0f}% in {horizon_days} days — consider selling now.",
                        detail)
    return Decision("HOLD", move, confidence,
                    "Price looks steady — sell at your convenience.", detail)


# --- wording -------------------------------------------------------------

_HINGLISH = {
    "SELL": "Abhi bechna behtar ho sakta hai",
    "WAIT": "Thoda ruk kar bechne mein fayda ho sakta hai",
    "HOLD": "Bhaav sthir hai — apni suvidha se bechein",
    "LOW_CONFIDENCE": "Is hafte signal kamzor hai — koi pakka salah nahi",
    "INSUFFICIENT_DATA": "Abhi itna data nahi ki salah de saken",
}


def _template(crop: str, mandi: str, d: Decision) -> str:
    """Hedged Hindi/Hinglish template — the safe default and the Claude input."""
    b = d.detail["band"]
    line = _HINGLISH.get(d.state, d.headline_en)
    if d.state in ("SELL", "WAIT", "HOLD"):
        return (f"{crop} @ {mandi}: aaj ~Rs{d.detail['current']}/qtl. "
                f"{d.detail['horizon']} din mein anumaan Rs{b[0]}-{b[1]} "
                f"(sambhavna {int(d.confidence*100)}%). {line}. "
                f"Yeh anumaan hai, guarantee nahi.")
    return f"{crop} @ {mandi}: {line}."


def word(crop: str, mandi: str, d: Decision, language: str = "hinglish") -> str:
    """Return farmer-facing text. Uses Claude to naturalise the template if a key is
    configured; otherwise returns the template as-is. Claude can only reword — the
    numbers and decision are fixed inputs."""
    template = _template(crop, mandi, d)
    try:
        from app.core.config import settings
        if not settings.anthropic_api_key:
            return template
        from anthropic import Anthropic
        client = Anthropic(api_key=settings.anthropic_api_key)
        sys_prompt = (
            "You reword a farm-price advisory for an Indian farmer in simple, warm "
            f"{language}. STRICT RULES: keep every number, the price range, the "
            "confidence %, and the decision EXACTLY as given. Never add a number. "
            "Never change SELL/WAIT/HOLD. Keep the 'estimate, not a guarantee' hedge. "
            "One or two short sentences."
        )
        msg = client.messages.create(
            model="claude-haiku-4-5-20251001", max_tokens=200,
            system=sys_prompt,
            messages=[{"role": "user", "content": f"Reword this: {template}"}])
        return msg.content[0].text.strip()
    except Exception:
        return template  # any failure -> safe template, never block the farmer
