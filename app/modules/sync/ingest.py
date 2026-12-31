"""Daily AGMARKNET ingestion: fetch -> raw archive -> clean -> upsert price_history.

Run:  python -m app.modules.sync.ingest [days_back]   (default 14)

Scope (Blueprint §7): all Madhya Pradesh markets for the 5 candidate crops
(wheat, paddy, soybean, mustard, onion). We ingest the whole state, wider than
the Indore/Bhopal/Satna launch districts, because the >=60% reporting-days
data-quality gate needs data on every candidate pair before we lock the final 3-5.

Re-runnable: already-stored (crop, mandi, date) rows are skipped, so a daily
cron run just tops up the newest days. Deep historical backfill (1-2 years for
training) = same code with days_back=365+, once a personal data.gov.in API key
is in .env (the sample key is too rate-limited for that).
"""

import logging
import sys
from datetime import date, datetime, timedelta

from sqlalchemy import select

from app.core.db import SessionLocal, init_db
from app.core.models import Crop, Mandi, PriceHistory
from app.modules.sync import agmarknet

log = logging.getLogger(__name__)

STATE = "Madhya Pradesh"
DEFAULT_DAYS_BACK = 14

# name -> (AGMARKNET commodity string, is_perishable)
CANDIDATE_CROPS = {
    "Wheat": ("Wheat", False),
    "Paddy": ("Paddy(Dhan)(Common)", False),
    "Soybean": ("Soyabean", False),
    "Mustard": ("Mustard", False),
    "Onion": ("Onion", True),
}


def _norm(record: dict) -> dict:
    """Lower-case keys — the API has shipped both 'State' and 'state' over time."""
    return {k.lower(): v for k, v in record.items()}


def _price(value) -> float | None:
    """API prices are Rs/quintal strings; junk like '0', '', 'NR' means missing."""
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if price > 0 else None


def _date(value) -> datetime | None:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(str(value).strip(), fmt)
        except (TypeError, ValueError):
            continue
    return None


def seed_crops(session) -> dict[str, Crop]:
    crops = {}
    for name, (api_name, perishable) in CANDIDATE_CROPS.items():
        crop = session.scalar(select(Crop).where(Crop.name == name))
        if crop is None:
            crop = Crop(name=name, agmarknet_commodity=api_name, is_perishable=perishable)
            session.add(crop)
        crops[name] = crop
    session.flush()
    return crops


def _get_mandi(session, cache: dict, name: str, district: str) -> Mandi:
    key = (name, district)
    if key in cache:
        return cache[key]
    mandi = session.scalar(
        select(Mandi).where(Mandi.name == name, Mandi.district == district, Mandi.state == STATE)
    )
    if mandi is None:
        mandi = Mandi(name=name, district=district, state=STATE)
        session.add(mandi)
        session.flush()
    cache[key] = mandi
    return mandi


def _upsert_records(session, crop: Crop, mandi_cache: dict, records: list[dict],
                    stats: dict) -> None:
    """Clean one batch of raw records and upsert into price_history, committing once.
    Updates stats in place. Idempotent: existing (crop, mandi, date) rows count as dupes."""
    seen: set[tuple] = set()
    pending: list[dict] = []
    for rec in records:
        row = _norm(rec)
        modal = _price(row.get("modal_price"))
        price_date = _date(row.get("arrival_date"))
        market = (row.get("market") or "").strip()
        district = (row.get("district") or "").strip()
        if modal is None or price_date is None or not market:
            stats["skipped_junk"] += 1
            continue

        mandi = _get_mandi(session, mandi_cache, market, district)
        key = (crop.id, mandi.id, price_date.date())
        if key in seen:
            stats["skipped_dupe"] += 1
            continue
        seen.add(key)

        pending.append(dict(
            crop_id=crop.id,
            mandi_id=mandi.id,
            price_date=price_date.date(),
            min_price=_price(row.get("min_price")),
            max_price=_price(row.get("max_price")),
            modal_price=modal,
            variety=(row.get("variety") or "").strip() or None,
            is_imputed=False,
            source="agmarknet",
        ))

    if not pending:
        session.commit()
        return

    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert as dialect_insert
    else:
        from sqlalchemy.dialects.sqlite import insert as dialect_insert
    inserted = 0
    for i in range(0, len(pending), 5000):
        chunk = pending[i:i + 5000]
        stmt = dialect_insert(PriceHistory).values(chunk).on_conflict_do_nothing(
            index_elements=["crop_id", "mandi_id", "price_date"]
        ).returning(PriceHistory.id)
        inserted += len(session.execute(stmt).fetchall())
    session.commit()
    stats["inserted"] += inserted
    stats["skipped_dupe"] += len(pending) - inserted


def ingest_crop(session, crop: Crop, mandi_cache: dict, days: list[date]) -> dict:
    """Fetch one commodity for MP day-by-day, committing each day so progress
    survives a mid-run rate-limit. A day that fails after all retries is skipped
    (counted), not fatal — a later re-run tops it up (upsert is idempotent)."""
    stats = {"fetched": 0, "inserted": 0, "skipped_junk": 0,
             "skipped_dupe": 0, "failed_days": 0, "raw_file": ""}
    all_records: list[dict] = []
    for day in days:
        try:
            day_records = agmarknet.fetch_day(STATE, crop.agmarknet_commodity, day)
        except RuntimeError as err:
            stats["failed_days"] += 1
            log.warning("  %s %s skipped: %s", crop.name, day, err)
            continue
        stats["fetched"] += len(day_records)
        all_records.extend(day_records)
        # Commit per day: a 429 on a later day can't discard what we already have.
        _upsert_records(session, crop, mandi_cache, day_records, stats)

    if all_records:
        stats["raw_file"] = str(agmarknet.save_raw(all_records, crop.name.lower()))
    return stats


def run(days_back: int = DEFAULT_DAYS_BACK) -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
    init_db()
    today = date.today()
    days = [today - timedelta(days=i) for i in range(days_back)]
    with SessionLocal() as session:
        crops = seed_crops(session)
        session.commit()
        mandi_cache: dict = {}
        print(f"KisanIQ ingestion - {STATE}, {len(crops)} candidate crops, "
              f"last {days_back} days ({days[-1]} .. {days[0]})")
        for name, crop in crops.items():
            stats = ingest_crop(session, crop, mandi_cache, days)
            print(f"  {name:<9} fetched={stats['fetched']:>5}  inserted={stats['inserted']:>5}  "
                  f"junk={stats['skipped_junk']}  dupes={stats['skipped_dupe']}  "
                  f"failed_days={stats['failed_days']}")


if __name__ == "__main__":
    run(int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_DAYS_BACK)
