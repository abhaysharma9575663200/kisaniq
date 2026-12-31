"""Show the full decision spine for every active pair: forecast -> decision -> message.

    python -m app.modules.advisory.run

Read-only: generates forecasts in memory and prints the advisory a farmer would get.
It does NOT write predictions (use `python -m app.modules.forecast.predict --commit`
for that) or send anything.
"""

from sqlalchemy import select

from app.core.db import SessionLocal, init_db
from app.core.models import SupportedPair
from app.modules.advisory import engine
from app.modules.forecast import features as F
from app.modules.forecast.predict import predict_pair


def run() -> None:
    init_db()
    with SessionLocal() as session:
        pairs = session.scalars(
            select(SupportedPair).where(SupportedPair.is_active.is_(True))).all()
        for pair in pairs:
            raw = F.load_series(session, pair.crop_id, pair.mandi_id)
            history_days = int(raw["modal_price"].notna().sum()) if not raw.empty else 0
            recs = predict_pair(session, pair, commit=False)
            if not recs:
                print(f"\n{pair.crop.name} @ {pair.mandi.name}: INSUFFICIENT_DATA")
                continue
            print(f"\n{'='*70}\n{pair.crop.name} @ {pair.mandi.name} ({pair.mandi.district})")
            for r in recs:
                d = engine.decide(
                    current_price=r["current_price"], predicted_modal=r["predicted_modal"],
                    predicted_min=r["predicted_min"], predicted_max=r["predicted_max"],
                    confidence=r["confidence"], horizon_days=r["horizon"],
                    history_days=history_days)
                msg = engine.word(pair.crop.name, pair.mandi.name, d)
                print(f"  [t+{r['horizon']:>2}] {d.state:17} move={d.expected_move_pct:+5.1f}%  "
                      f"conf={d.confidence:.0%}")
                print(f"        -> {msg}")


if __name__ == "__main__":
    run()
