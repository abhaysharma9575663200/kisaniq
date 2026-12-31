"""Backfill predictions.actual_modal_price — the predicted-vs-actual funder proof.

For every prediction whose target_date has passed and still has no actual, look up
what the price actually was and record it. Markets close on some days, so if there
is no row exactly on target_date we take the nearest observed price within a few
days. Idempotent: only fills rows where actual_modal_price IS NULL.

Also prints a running accuracy scorecard (MAPE + directional accuracy on REAL
outcomes) — this is the number that matters most to funders, computed on live
predictions rather than a backtest.

Run:
    python -m app.modules.sync.backfill_actuals            # preview
    python -m app.modules.sync.backfill_actuals --commit   # write actuals
"""

import sys
from datetime import date, timedelta

from sqlalchemy import and_, func, select

from app.core.db import SessionLocal, init_db
from app.core.models import Prediction, PriceHistory, SupportedPair

NEAREST_WINDOW_DAYS = 3  # if the market was shut on target_date, look this far around


def _actual_near(session, crop_id: int, mandi_id: int, target: date):
    """Modal price on target_date, else the closest observed price within the window."""
    lo, hi = target - timedelta(days=NEAREST_WINDOW_DAYS), target + timedelta(days=NEAREST_WINDOW_DAYS)
    rows = session.execute(
        select(PriceHistory.price_date, PriceHistory.modal_price)
        .where(PriceHistory.crop_id == crop_id, PriceHistory.mandi_id == mandi_id,
               PriceHistory.price_date >= lo, PriceHistory.price_date <= hi)
    ).all()
    if not rows:
        return None, None
    best = min(rows, key=lambda r: abs((r.price_date - target).days))
    return float(best.modal_price), best.price_date


def run(commit: bool = False) -> None:
    init_db()
    today = date.today()
    with SessionLocal() as session:
        pair_of = {p.id: p for p in session.scalars(select(SupportedPair))}
        due = session.scalars(
            select(Prediction).where(and_(
                Prediction.target_date <= today,
                Prediction.actual_modal_price.is_(None)))
        ).all()
        print(f"{len(due)} predictions are due for an actual (target_date <= {today}).")

        filled = 0
        for pred in due:
            pair = pair_of.get(pred.pair_id)
            if not pair:
                continue
            actual, on_date = _actual_near(session, pair.crop_id, pair.mandi_id, pred.target_date)
            if actual is None:
                print(f"  pair={pred.pair_id} h={pred.horizon_days} target={pred.target_date}: "
                      f"no actual within +/-{NEAREST_WINDOW_DAYS}d yet.")
                continue
            filled += 1
            if commit:
                pred.actual_modal_price = actual
            err = abs(pred.predicted_modal - actual) / actual * 100 if actual else 0
            print(f"  pair={pred.pair_id} h={pred.horizon_days} target={pred.target_date}: "
                  f"pred Rs{pred.predicted_modal:.0f} vs actual Rs{actual:.0f} "
                  f"(on {on_date}, err {err:.1f}%)")
        if commit:
            session.commit()
            print(f"\n-> {filled} actuals written.")
        else:
            print(f"\nPreview — {filled} would be filled. Re-run with --commit to write.")

        _scorecard(session)


def _scorecard(session) -> None:
    """MAPE + directional accuracy on predictions that now have a real actual."""
    done = session.scalars(
        select(Prediction).where(Prediction.actual_modal_price.is_not(None))).all()
    if not done:
        print("\nLive scorecard: no settled predictions yet (target dates still in the future).")
        return
    # Directional accuracy needs the price at prediction time; reconstruct from history.
    pair_of = {p.id: p for p in session.scalars(select(SupportedPair))}
    hits = comps = 0
    ape = []
    for pred in done:
        ape.append(abs(pred.predicted_modal - pred.actual_modal_price) / pred.actual_modal_price * 100)
        pair = pair_of.get(pred.pair_id)
        from_date = pred.target_date - timedelta(days=pred.horizon_days)
        base, _ = _actual_near(session, pair.crop_id, pair.mandi_id, from_date)
        if base:
            comps += 1
            if (pred.predicted_modal > base) == (pred.actual_modal_price > base):
                hits += 1
    mape = sum(ape) / len(ape)
    print(f"\nLive scorecard ({len(done)} settled): MAPE={mape:.2f}%", end="")
    if comps:
        print(f"  directional_accuracy={100*hits/comps:.1f}% (n={comps})")
    else:
        print()


if __name__ == "__main__":
    run(commit="--commit" in sys.argv[1:])
