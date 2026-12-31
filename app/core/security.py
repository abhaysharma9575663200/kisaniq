"""Cookie signing — stops login-cookie forgery / IDOR.

The login cookie carries a farmer id. Without a signature anyone could set
`kiq_farmer=1` and impersonate that farmer. We HMAC-sign the value so a tampered
cookie is rejected. Uses only the stdlib (hmac/hashlib) — no new dependency.

Secret: from JWT_SECRET env if set, else a random secret persisted to
`.session_secret` (gitignored) so signatures survive restarts.
"""

import hashlib
import hmac
import secrets
from pathlib import Path

from app.core.config import settings

_SECRET_FILE = Path(".session_secret")


def _load_secret() -> bytes:
    if settings.jwt_secret:
        return settings.jwt_secret.encode()
    if _SECRET_FILE.exists():
        val = _SECRET_FILE.read_text(encoding="utf-8").strip()
        if val:
            return val.encode()
    val = secrets.token_hex(32)
    try:
        _SECRET_FILE.write_text(val, encoding="utf-8")
    except OSError:
        pass  # read-only FS: fall back to an in-process secret (logs out on restart)
    return val.encode()


_SECRET = _load_secret()


def sign(value: str) -> str:
    """Return `value.signature` — the token to store in the cookie."""
    sig = hmac.new(_SECRET, value.encode(), hashlib.sha256).hexdigest()[:32]
    return f"{value}.{sig}"


def unsign(token: str | None) -> str | None:
    """Return the original value if the signature is valid, else None."""
    if not token or "." not in token:
        return None
    value, _, sig = token.rpartition(".")
    expected = hmac.new(_SECRET, value.encode(), hashlib.sha256).hexdigest()[:32]
    return value if hmac.compare_digest(sig, expected) else None
