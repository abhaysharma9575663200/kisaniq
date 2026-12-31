"""Data-quality gate — score every crop x mandi pair and lock the 3-5 launch pairs.

Blueprint §7 rule: a pair needs enough *reporting days* to train a forecast, so we
drop any pair below a coverage threshold (default 60% of trading days in the window)
and below a hard row floor. Passing pairs are ranked; a suggested shortlist balances
crop diversity and keeps at least one perishable (onion) so the product covers both
a volatile and a staple decision.

Run:
    python -m app.modules.forecast.data_quality [window_days]         # preview only
    python -m app.modules.forecast.data_quality [window_days] --commit  # write supported_pairs

Coverage denominator = calendar days in the window. Mandis close on Sundays/holidays,
so realistic maximum coverage is ~85%; 60% keeps pairs that report ~4 days/week.
Nothing is written unless --commit is passed, so this is safe to run repeatedly.
"""

import csv
import statistics
import sys
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.db import SessionLocal, init_db
from app.core.models import Crop, Mandi, PriceHistory, SupportedPair

DEFAULT_WINDOW_DAYS = 250
MIN_COVERAGE_PCT = 60.0   # Blueprint gate: <60% reporting days -> drop
MIN_REPORTING_DAYS = 40   # hard floor: fewer days than this can't train a useful model
SHORTLIST_SIZE = 5        # target 3-5 launch pairs
CSV_PATH = "data/data_quality_gate.csv"


def _analyse(session, window_start: date, window_end: date) -> list[dict]:
    """One GROUP BY pass: per-pair reporting days, span, avg price, avg arrivals."""
    window_days = (window_end - window_start).days + 1
    crop_name = {c.id: c.name for c in session.scalars(select(Crop))}
    crop_perish = {c.id: c.is_perishable for c in session.scalars(select(Crop))}
    mandi_name = {m.id: (m.name, m.district) for m in session.scalars(select(Mandi))}

    rows = session.execute(
        select(
            PriceHistory.crop_id,
            PriceHistory.mandi_id,
            func.count(func.distinct(PriceHistory.price_date)).label("reporting_days"),
            func.count().label("row_count"),
            func.min(PriceHistory.price_date).label("first_date"),
            func.max(PriceHistory.price_date).label("last_date"),
            func.avg(PriceHistory.modal_price).label("avg_price"),
            func.avg(PriceHistory.arrivals_qtl).label("avg_arrivals"),
        )
        .where(PriceHistory.price_date >= window_start,
               PriceHistory.price_date <= window_end)
        .group_by(PriceHistory.crop_id, PriceHistory.mandi_id)
    ).all()

    pairs = []
    for r in rows:
        coverage = 100.0 * r.reporting_days / window_days
        name, district = mandi_name.get(r.mandi_id, ("?", "?"))
        pairs.append(dict(
            crop_id=r.crop_id,
            mandi_id=r.mandi_id,
            crop=crop_name.get(r.crop_id, str(r.crop_id)),
            mandi=name,
            district=district,
            is_perishable=crop_perish.get(r.crop_id, False),
            reporting_days=r.reporting_days,
            coverage_pct=round(coverage, 1),
            row_count=r.row_count,
            first_date=r.first_date,
            last_date=r.last_date,
            avg_price=round(float(r.avg_price), 0) if r.avg_price is not None else None,
            avg_arrivals=round(float(r.avg_arrivals), 0) if r.avg_arrivals is not None else None,
            cv_pct=None,  # filled for passing pairs only (needs a second query)
        ))
    return pairs


def _add_volatility(session, window_start: date, window_end: date, pairs: list[dict]) -> None:
    """Coefficient of variation (std/mean of modal price) — computed in Python so it
    works on SQLite too (no stddev). Only for passing pairs to keep it cheap."""
    for p in pairs:
        prices = session.scalars(
            select(PriceHistory.modal_price)
            .where(PriceHistory.crop_id == p["crop_id"],
                   PriceHistory.mandi_id == p["mandi_id"],
                   PriceHistory.price_date >= window_start,
                   PriceHistory.price_date <= window_end)
        ).all()
        prices = [x for x in prices if x]
        if len(prices) >= 2:
            mean = statistics.fmean(prices)
            p["cv_pct"] = round(100.0 * statistics.pstdev(prices) / mean, 1) if mean else None


def _passes(p: dict) -> bool:
    return p["coverage_pct"] >= MIN_COVERAGE_PCT and p["reporting_days"] >= MIN_REPORTING_DAYS


def _shortlist(passing: list[dict]) -> list[dict]:
    """Balance crop diversity: take the best pair per crop first (round-robin by
    coverage), then fill remaining slots with the next-best across all crops.
    Guarantees at least one perishable if any perishable pair passes."""
    by_crop: dict[str, list[dict]] = {}
    for p in sorted(passing, key=lambda x: (-x["coverage_pct"], -x["reporting_days"])):
        by_crop.setdefault(p["crop"], []).append(p)

    picked: list[dict] = []
    # Round 1: best pair from each crop.
    for crop in sorted(by_crop, key=lambda c: -by_crop[c][0]["coverage_pct"]):
        if len(picked) < SHORTLIST_SIZE:
            picked.append(by_crop[crop][0])

    # Ensure a perishable (onion) is represented if one passed.
    if not any(p["is_perishable"] for p in picked):
        perish = next((p for c in by_crop.values() for p in c if p["is_perishable"]), None)
        if perish and picked:
            picked[-1] = perish  # swap out the weakest slot

    # Round 2: fill any remaining slots with the next-best unused pairs.
    used = {(p["crop_id"], p["mandi_id"]) for p in picked}
    for p in sorted(passing, key=lambda x: (-x["coverage_pct"], -x["reporting_days"])):
        if len(picked) >= SHORTLIST_SIZE:
            break
        if (p["crop_id"], p["mandi_id"]) not in used:
            picked.append(p)
            used.add((p["crop_id"], p["mandi_id"]))
    return picked


def _write_csv(pairs: list[dict]) -> None:
    cols = ["crop", "mandi", "district", "is_perishable", "reporting_days",
            "coverage_pct", "row_count", "cv_pct", "avg_price", "avg_arrivals",
            "first_date", "last_date"]
    with open(CSV_PATH, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for p in sorted(pairs, key=lambda x: (-x["coverage_pct"], -x["reporting_days"])):
            w.writerow(p)


def _commit_shortlist(session, shortlist: list[dict]) -> None:
    """Upsert the chosen pairs into supported_pairs (is_active=True + reporting_pct)."""
    dialect = session.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    for p in shortlist:
        stmt = insert(SupportedPair).values(
            crop_id=p["crop_id"], mandi_id=p["mandi_id"],
            is_active=True, reporting_pct=p["coverage_pct"],
        ).on_conflict_do_update(
            index_elements=["crop_id", "mandi_id"],
            set_=dict(is_active=True, reporting_pct=p["coverage_pct"]),
        )
        session.execute(stmt)
    session.commit()


def run(window_days: int = DEFAULT_WINDOW_DAYS, commit: bool = False) -> None:
    init_db()
    with SessionLocal() as session:
        latest = session.scalar(select(func.max(PriceHistory.price_date)))
        if latest is None:
            print("No price data yet — run the ingest first.")
            return
        window_start = latest - timedelta(days=window_days - 1)
        window_end = latest
        print(f"Data-quality gate — window {window_start} .. {window_end} "
              f"({window_days} days)")
        print(f"Gate: coverage >= {MIN_COVERAGE_PCT}%  AND  reporting_days >= {MIN_REPORTING_DAYS}\n")

        pairs = _analyse(session, window_start, window_end)
        if not pairs:
            print("No pairs in window.")
            return
        passing = [p for p in pairs if _passes(p)]
        _add_volatility(session, window_start, window_end, passing)
        _write_csv(pairs)

        print(f"Evaluated {len(pairs)} crop x mandi pairs -> {len(passing)} PASS the gate.")
        print(f"(full ranked table written to {CSV_PATH})\n")

        # Per-crop top passers, for visibility.
        by_crop: dict[str, list[dict]] = {}
        for p in passing:
            by_crop.setdefault(p["crop"], []).append(p)
        for crop in sorted(by_crop):
            top = sorted(by_crop[crop], key=lambda x: -x["coverage_pct"])[:5]
            print(f"  {crop}  ({len(by_crop[crop])} pass)")
            for p in top:
                cv = f"{p['cv_pct']}%" if p["cv_pct"] is not None else "  -  "
                print(f"     {p['mandi'][:22]:22} {p['district'][:14]:14} "
                      f"cov={p['coverage_pct']:5.1f}%  days={p['reporting_days']:3}  "
                      f"vol(CV)={cv:>6}  avg=Rs{p['avg_price']}")
            print()

        shortlist = _shortlist(passing)
        print("=" * 68)
        print(f"SUGGESTED LAUNCH SHORTLIST ({len(shortlist)} pairs):")
        for p in shortlist:
            tag = "perishable" if p["is_perishable"] else "staple"
            print(f"  * {p['crop']:9} @ {p['mandi'][:22]:22} ({p['district']}) "
                  f"cov={p['coverage_pct']}%  [{tag}]")
        print("=" * 68)

        if commit:
            _commit_shortlist(session, shortlist)
            print(f"\nCommitted {len(shortlist)} pairs to supported_pairs (is_active=True).")
        else:
            print("\nPreview only — nothing written. Re-run with --commit to lock these "
                  "pairs into supported_pairs.")


if __name__ == "__main__":
    args = [a for a in sys.argv[1:]]
    commit = "--commit" in args
    nums = [int(a) for a in args if a.isdigit()]
    run(nums[0] if nums else DEFAULT_WINDOW_DAYS, commit=commit)
