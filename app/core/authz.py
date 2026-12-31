"""Authorization guards.

`require_admin` protects the internal /admin dashboard with HTTP Basic auth:
  * If ADMIN_PASSWORD is set -> credentials are required and checked in constant time.
  * If it's empty in PRODUCTION -> the dashboard is locked shut (fail closed) so we
    never accidentally expose business data on a public URL.
  * If it's empty in DEVELOPMENT -> left open for local convenience.
"""

import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from app.core.config import settings

_basic = HTTPBasic(auto_error=False)

_UNAUTH = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Admin login required.",
    headers={"WWW-Authenticate": 'Basic realm="KisanIQ Admin"'},
)


def require_admin(credentials: HTTPBasicCredentials | None = Depends(_basic)) -> str:
    # No password configured.
    if not settings.admin_password:
        if settings.is_production:
            # Fail closed: never serve the dashboard unprotected in production.
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Admin dashboard is not configured. Set ADMIN_PASSWORD.",
            )
        return "dev"  # open locally

    if credentials is None:
        raise _UNAUTH

    # Constant-time comparison on both fields to avoid timing/username leaks.
    user_ok = secrets.compare_digest(credentials.username, settings.admin_user)
    pass_ok = secrets.compare_digest(credentials.password, settings.admin_password)
    if not (user_ok and pass_ok):
        raise _UNAUTH
    return credentials.username
