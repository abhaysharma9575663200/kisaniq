"""Shared rate limiter (slowapi).

One Limiter instance the whole app imports, so sensitive endpoints (login,
register, AI assistant, photo upload) can be throttled per client IP to stop
brute-force phone enumeration, LLM cost abuse and upload floods.

Keyed on the real client IP (X-Forwarded-For aware, since we sit behind a
platform load balancer in production).
"""

from slowapi import Limiter
from slowapi.util import get_remote_address

from app.core.config import settings


def _client_ip(request) -> str:
    # Behind a proxy, the platform sets X-Forwarded-For; take the first hop.
    if settings.behind_proxy:
        fwd = request.headers.get("x-forwarded-for")
        if fwd:
            return fwd.split(",")[0].strip()
    return get_remote_address(request)


limiter = Limiter(
    key_func=_client_ip,
    enabled=settings.rate_limit_enabled,
    default_limits=[],  # opt-in per route; no global limit
)
