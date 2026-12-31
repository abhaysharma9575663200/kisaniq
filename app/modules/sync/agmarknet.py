"""AGMARKNET daily mandi prices via the data.gov.in open API.

Resource: "Variety-wise Daily Market Prices" (35985678...) — full history
(~80M rows nationally), updated daily. Chosen over the "current daily price"
resource (9ef84268...) because model training needs history, not just today.

Verified quirks (2026-07-03):
- The API stalls forever on Python's default User-Agent; a browser UA works.
- Filter keys are exact field names: filters[State], filters[Commodity],
  filters[Arrival_Date] (DD/MM/YYYY). The '.keyword' suffix returns 0 rows.

Honesty rules (Blueprint §7): keep a raw copy always, retry with backoff,
handle junk rows gracefully.
"""

import json
import logging
import time
from datetime import date, datetime, timezone
from pathlib import Path

import requests

from app.core.config import settings

log = logging.getLogger(__name__)

RESOURCE_ID = "35985678-0d79-46b4-9ed6-6f13308a1d24"
BASE_URL = f"https://api.data.gov.in/resource/{RESOURCE_ID}"
# Public sample key published by data.gov.in — heavily rate-limited, dev only.
SAMPLE_API_KEY = "579b464db66ec23bdd000001cdd3946e44ce4aad7209ff7b23ac571b"

HEADERS = {
    # Required: the API never responds to python-requests' default UA.
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"),
    "Accept": "application/json",
}

RAW_DIR = Path("data/raw")
PAGE_SIZE = 1000
MAX_RETRIES = 6           # 429s clear on their own — be patient rather than abort
POLITE_DELAY_S = 0.5      # between paginated calls — sample key is fragile
MIN_CALL_SPACING_S = 1.2  # floor between ANY two calls — avoids the burst 429
RATE_LIMIT_BACKOFF_S = 20 # base wait after a 429 (grows per attempt)

_last_call_ts = 0.0


def _throttle() -> None:
    """Guarantee a minimum gap between calls so we never trip the burst limit."""
    global _last_call_ts
    gap = time.monotonic() - _last_call_ts
    if gap < MIN_CALL_SPACING_S:
        time.sleep(MIN_CALL_SPACING_S - gap)
    _last_call_ts = time.monotonic()


_warned_sample_key = False


def _api_key() -> str:
    global _warned_sample_key
    if settings.data_gov_in_api_key:
        return settings.data_gov_in_api_key
    if not _warned_sample_key:
        log.warning("DATA_GOV_IN_API_KEY not set - using the public sample key (rate-limited).")
        _warned_sample_key = True
    return SAMPLE_API_KEY


def _get(params: dict) -> dict:
    """One API call with throttling + retry. 429 (rate limit) waits much longer
    than a transient network error, and honours a Retry-After header if given."""
    last_err: Exception | None = None
    for attempt in range(MAX_RETRIES):
        _throttle()
        try:
            resp = requests.get(BASE_URL, params=params, headers=HEADERS, timeout=60)
            resp.raise_for_status()
            return resp.json()
        except requests.HTTPError as err:
            last_err = err
            if err.response is not None and err.response.status_code == 429:
                retry_after = err.response.headers.get("Retry-After")
                wait = int(retry_after) if retry_after and retry_after.isdigit() \
                    else RATE_LIMIT_BACKOFF_S * (attempt + 1)
                log.warning("AGMARKNET rate-limited (429, attempt %d/%d) - cooling down %ds",
                            attempt + 1, MAX_RETRIES, wait)
            else:
                wait = 2**attempt
                log.warning("AGMARKNET HTTP error (attempt %d/%d): %s - retrying in %ds",
                            attempt + 1, MAX_RETRIES, err, wait)
            time.sleep(wait)
        except (requests.RequestException, ValueError) as err:
            last_err = err
            wait = 2**attempt
            log.warning("AGMARKNET call failed (attempt %d/%d): %s - retrying in %ds",
                        attempt + 1, MAX_RETRIES, err, wait)
            time.sleep(wait)
    raise RuntimeError(f"AGMARKNET unreachable after {MAX_RETRIES} retries") from last_err


def fetch_day(state: str, commodity: str, day: date) -> list[dict]:
    """All records for one state + commodity + arrival date, paginated."""
    records: list[dict] = []
    offset = 0
    while True:
        payload = _get({
            "api-key": _api_key(),
            "format": "json",
            "limit": PAGE_SIZE,
            "offset": offset,
            "filters[State]": state,
            "filters[Commodity]": commodity,
            "filters[Arrival_Date]": day.strftime("%d/%m/%Y"),
        })
        batch = payload.get("records", [])
        records.extend(batch)
        total = int(payload.get("total", 0))
        offset += len(batch)
        if not batch or offset >= total:
            break
        time.sleep(POLITE_DELAY_S)
    return records


def save_raw(records: list[dict], label: str) -> Path:
    """Never-overwrite raw archive: one timestamped JSON file per fetch."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = RAW_DIR / f"agmarknet_{label}_{stamp}.json"
    path.write_text(json.dumps(records, ensure_ascii=False, indent=1), encoding="utf-8")
    return path
