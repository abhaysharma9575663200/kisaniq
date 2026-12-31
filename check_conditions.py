"""KisanIQ pre-flight checker — re-run anytime: python check_conditions.py

Checks that this computer has what KisanIQ needs to run.
Exit code 0 = all hard conditions pass; 1 = something needs fixing.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import subprocess
import sys

GREEN, RED, YELLOW, RESET = "\033[92m", "\033[91m", "\033[93m", "\033[0m"
failures: list[str] = []
warnings: list[str] = []


def show(ok: bool, label: str, detail: str = "", warn_only: bool = False) -> None:
    if ok:
        print(f"  {GREEN}PASS{RESET}  {label}  {detail}")
    elif warn_only:
        print(f"  {YELLOW}WARN{RESET}  {label}  {detail}")
        warnings.append(label)
    else:
        print(f"  {RED}FAIL{RESET}  {label}  {detail}")
        failures.append(label)


print("\nA - Local tools")
show(sys.version_info >= (3, 11), "Python 3.11+", sys.version.split()[0])
for tool, required in [("node", True), ("git", True), ("docker", False), ("psql", False)]:
    path = shutil.which(tool)
    show(path is not None, tool, path or "not on PATH", warn_only=not required)

print("\nB - Python packages (run inside .venv)")
PACKAGES = [
    "fastapi", "uvicorn", "pydantic", "sqlalchemy", "alembic", "psycopg",
    "apscheduler", "pandas", "sklearn", "xgboost", "prophet", "anthropic",
    "jose", "passlib", "slowapi", "pytest",
]
for pkg in PACKAGES:
    show(importlib.util.find_spec(pkg) is not None, pkg)

print("\nC - Secrets & env (from .env)")
try:
    from dotenv import load_dotenv  # noqa: PLC0415

    load_dotenv()
except ImportError:
    pass
ENV_KEYS = [
    ("DATA_GOV_IN_API_KEY", "AGMARKNET daily sync"),
    ("DATABASE_URL", "PostgreSQL connection"),
    ("ANTHROPIC_API_KEY", "Claude advisory wording"),
    ("WHATSAPP_TOKEN", "WhatsApp Cloud API (Week 2)"),
    ("BHASHINI_API_KEY", "Voice TTS/ASR (Week 2/4)"),
]
for key, why in ENV_KEYS:
    show(bool(os.environ.get(key)), key, why, warn_only=True)

print("\nD - External services reachable")
try:
    import httpx  # noqa: PLC0415

    for name, url in [
        ("Open-Meteo", "https://api.open-meteo.com/v1/forecast?latitude=22.72&longitude=75.86&daily=precipitation_sum&forecast_days=1"),
        ("AGMARKNET portal", "https://agmarknet.gov.in"),
    ]:
        try:
            code = httpx.get(url, timeout=20, follow_redirects=True).status_code
            show(code == 200, name, f"HTTP {code}")
        except Exception as exc:  # noqa: BLE001
            show(False, name, str(exc))
    key = os.environ.get("DATA_GOV_IN_API_KEY")
    if key:
        url = (
            "https://api.data.gov.in/resource/9ef84268-d588-465a-a308-a864a43d0070"
            f"?api-key={key}&format=json&limit=1"
        )
        try:
            code = httpx.get(url, timeout=30).status_code
            show(code == 200, "data.gov.in with your key", f"HTTP {code}")
        except Exception as exc:  # noqa: BLE001
            show(False, "data.gov.in with your key", str(exc))
    else:
        show(False, "data.gov.in API key", "set DATA_GOV_IN_API_KEY to test the feed", warn_only=True)
except ImportError:
    show(False, "httpx", "install requirements first")

print()
if failures:
    print(f"{RED}{len(failures)} hard condition(s) failing:{RESET} " + ", ".join(failures))
    sys.exit(1)
msg = f" ({len(warnings)} warning(s): " + ", ".join(warnings) + ")" if warnings else ""
print(f"{GREEN}All hard conditions pass{RESET}{msg}")
sys.exit(0)
