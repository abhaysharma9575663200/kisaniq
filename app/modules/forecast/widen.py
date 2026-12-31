"""Widen the launch shortlist by ADDING showcase pairs — without disturbing the
locked launch pairs (Blueprint's Wk-3 "widen" step).

Why this is separate from data_quality's --commit: that path rebuilds the whole
suggested shortlist and would overwrite the carefully-locked Gwalior-Chambal launch
pairs. This one is purely additive — it upserts the named pairs to is_active=True and
leaves every existing pair exactly as it is.

Default target = the ONION showcase. Onion doesn't grow in the Gwalior-Chambal launch
mandis (it's a Malwa/Nimar crop), so these pairs live in Malwa (Indore/Khandwa/
Shajapur). They're the product's volatile-crop story: high price swings = large
sell-timing value, which staples (wheat/mustard) barely show. All three clear the
data-quality gate (coverage 79-84%, CV 25-47%).

For each added pair we then run the real pipeline so the site shows genuine numbers:
  1. train  → writes model_runs (validated MAPE + directional accuracy)
  2. predict → writes t+7/t+14 predictions (band = validation MAPE, conf = DirAcc)

Run:
    python -m app.modules.forecast.widen            # preview (nothing written)
    python -m app.modules.forecast.widen --commit   # add pairs, train, predict
"""

import sys

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.core.db import SessionLocal, init_db
from app.core.models import Crop, Mandi, SupportedPair
from app.modules.forecast import predict as P
from app.modules.forecast import train as T

# (crop name, mandi-name prefix, coverage% from the data-quality gate). The onion
# showcase — flagship (Indore), highest-coverage (Khandwa), most-volatile (Shajapur).
ONION_SHOWCASE = [
    ("Onion", "Indore",   81.2),
    ("Onion", "Khandwa",  83.6),
    ("Onion", "Shajapur", 78.8),
]


def _resolve(session, crop_name: str, mandi_prefix: str):
    crop = session.scalar(select(Crop).where(Crop.name == crop_name))
    mandi = session.scalar(select(Mandi).where(Mandi.name.like(f"{mandi_prefix}%")))
    return crop, mandi


def _add_pair(session, crop: Crop, mandi: Mandi, coverage: float) -> bool:
    """Additive upsert: activate this one pair, leave all others untouched.
    Returns True if it was newly created."""
    existing = session.scalar(select(SupportedPair).where(
        SupportedPair.crop_id == crop.id, SupportedPair.mandi_id == mandi.id))
    dialect = session.get_bind().dialect.name
    insert = pg_insert if dialect == "postgresql" else sqlite_insert
    stmt = insert(SupportedPair).values(
        crop_id=crop.id, mandi_id=mandi.id, is_active=True, reporting_pct=coverage,
    ).on_conflict_do_update(
        index_elements=["crop_id", "mandi_id"],
        set_=dict(is_active=True, reporting_pct=coverage))
    session.execute(stmt)
    session.commit()
    return existing is None


def run(targets=ONION_SHOWCASE, commit: bool = False) -> None:
    init_db()
    with SessionLocal() as session:
        active_before = session.scalar(
            select(func.count()).select_from(SupportedPair).where(
                SupportedPair.is_active.is_(True)))
        print(f"Active pairs before: {active_before}. "
              f"Adding {len(targets)} pair(s) ({'writing' if commit else 'preview'}).\n")

        added = []
        for crop_name, mandi_prefix, coverage in targets:
            crop, mandi = _resolve(session, crop_name, mandi_prefix)
            if not crop or not mandi:
                print(f"  SKIP {crop_name} @ {mandi_prefix}: "
                      f"crop={bool(crop)}, mandi={bool(mandi)} (not in DB).")
                continue
            print(f"  {crop.name} @ {mandi.name} ({mandi.district})  cov={coverage}%")
            if commit:
                created = _add_pair(session, crop, mandi, coverage)
                print(f"    -> supported_pairs: {'created' if created else 'reactivated'}, is_active=True")
                added.append((crop, mandi))

        if not commit:
            print("\nPreview only — re-run with --commit to add these pairs, "
                  "train them, and write predictions.")
            return

        # Train each newly-added pair -> real model_runs (MAPE + directional accuracy).
        print("\n--- Training added pairs (writes model_runs) ---")
        for crop, mandi in added:
            T.evaluate_pair(session, crop, mandi, commit=True)

        # Predict each added pair -> t+7/t+14 predictions (band + confidence from above).
        print("\n--- Forecasting added pairs (writes predictions) ---")
        for crop, mandi in added:
            pair = session.scalar(select(SupportedPair).where(
                SupportedPair.crop_id == crop.id, SupportedPair.mandi_id == mandi.id))
            recs = P.predict_pair(session, pair, commit=True)
            if not recs:
                print(f"  {crop.name} @ {mandi.name}: not enough data to forecast.")
                continue
            head = recs[0]
            print(f"  {crop.name} @ {mandi.name}: today=Rs{head['current_price']:.0f}")
            for r in recs:
                move = (r["predicted_modal"] - r["current_price"]) / r["current_price"] * 100
                print(f"      t+{r['horizon']:>2}: Rs{r['predicted_min']:.0f}-{r['predicted_max']:.0f} "
                      f"({move:+.1f}%)  conf={r['confidence']:.0%}")
        print(f"\n-> Added {len(added)} pair(s). Launch pairs left untouched.")


if __name__ == "__main__":
    run(commit="--commit" in sys.argv[1:])
