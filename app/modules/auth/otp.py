"""One-time-password (OTP) login.

Closes the phone-only account-takeover hole: knowing a number is no longer enough
— you must prove control of it by entering a code sent to that phone.

Security properties:
  * Only an HMAC hash of the code is stored (a DB leak can't reveal live codes).
  * Codes expire (default 5 min) and are single-use (consumed on success).
  * A code is burned after too many wrong attempts (stops online guessing —
    6 digits + 5 tries = ~0.005% chance).
  * Resends are cooled down per number to stop SMS/WhatsApp bombing.

Delivery is pluggable: WhatsApp Cloud API when configured, otherwise the code is
logged and (in dev) returned to the caller so the flow is testable with no gateway.
"""

from __future__ import annotations

import hashlib
import hmac
import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.core.config import settings
from app.core.models import OtpChallenge
from app.core.security import _SECRET  # reuse the app's signing secret

logger = logging.getLogger("kisaniq.otp")


def _now() -> datetime:
    # Naive UTC, to match how the DB stores/returns these timestamp columns.
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash(code: str) -> str:
    return hmac.new(_SECRET, code.encode(), hashlib.sha256).hexdigest()


def _generate_code() -> str:
    # Cryptographically random, fixed-width, leading zeros allowed.
    n = 10 ** settings.otp_length
    return str(secrets.randbelow(n)).zfill(settings.otp_length)


def _deliver(phone: str, code: str) -> None:
    """Send the code. WhatsApp when wired; otherwise log it (dev)."""
    if settings.whatsapp_token and settings.whatsapp_phone_number_id and settings.sending_enabled:
        try:
            import httpx

            url = f"https://graph.facebook.com/v20.0/{settings.whatsapp_phone_number_id}/messages"
            body = {
                "messaging_product": "whatsapp",
                "to": phone,
                "type": "text",
                "text": {"body": f"KisanIQ login code: {code}\nValid for 5 minutes. Do not share it."},
            }
            httpx.post(url, json=body,
                       headers={"Authorization": f"Bearer {settings.whatsapp_token}"},
                       timeout=10)
            return
        except Exception as exc:  # pragma: no cover - network best-effort
            logger.warning("WhatsApp OTP send failed for %s: %s", phone[-4:], exc)
    # Fallback: log the code (visible in server logs only).
    logger.info("OTP for ****%s = %s (delivery not configured)", phone[-4:], code)


def request_code(session, phone: str, purpose: str = "login") -> dict:
    """Create and send a code. Returns {ok, cooldown?, dev_code?}."""
    phone = (phone or "").strip()
    if not phone:
        return {"ok": False, "error": "Phone number required."}

    now = _now()
    # Resend cooldown: refuse if a very recent code already exists.
    recent = session.scalar(
        select(OtpChallenge).where(OtpChallenge.phone == phone)
        .order_by(OtpChallenge.created_at.desc()).limit(1))
    if recent and (now - recent.created_at).total_seconds() < settings.otp_resend_cooldown:
        wait = int(settings.otp_resend_cooldown - (now - recent.created_at).total_seconds())
        return {"ok": False, "error": f"Please wait {wait}s before requesting another code."}

    # Invalidate any earlier live codes for this number (one active code at a time).
    session.execute(delete(OtpChallenge).where(
        OtpChallenge.phone == phone, OtpChallenge.consumed.is_(False)))

    code = _generate_code()
    session.add(OtpChallenge(
        phone=phone, code_hash=_hash(code), purpose=purpose,
        expires_at=now + timedelta(seconds=settings.otp_ttl_seconds)))
    session.commit()

    _deliver(phone, code)
    out = {"ok": True}
    # Dev convenience only — surfaced on-screen so you can test without a gateway.
    if settings.otp_dev_expose and not settings.is_production:
        out["dev_code"] = code
    return out


def verify_code(session, phone: str, code: str) -> dict:
    """Check a code. Returns {ok} or {ok: False, error}."""
    phone = (phone or "").strip()
    code = (code or "").strip()
    ch = session.scalar(
        select(OtpChallenge).where(
            OtpChallenge.phone == phone, OtpChallenge.consumed.is_(False))
        .order_by(OtpChallenge.created_at.desc()).limit(1))

    if ch is None:
        return {"ok": False, "error": "No active code. Please request a new one."}
    if _now() > ch.expires_at:
        return {"ok": False, "error": "Code expired. Please request a new one."}
    if ch.attempts >= settings.otp_max_attempts:
        ch.consumed = True
        session.commit()
        return {"ok": False, "error": "Too many wrong tries. Please request a new code."}

    # Constant-time compare against the stored hash.
    if not hmac.compare_digest(ch.code_hash, _hash(code)):
        ch.attempts += 1
        session.commit()
        left = settings.otp_max_attempts - ch.attempts
        return {"ok": False, "error": f"Wrong code. {left} tr{'y' if left == 1 else 'ies'} left."}

    ch.consumed = True
    session.commit()
    return {"ok": True}
