"""Generate live t+7 / t+14 forecasts for every active pair and write them to
the predictions table.

For each pair+horizon we train XGBoost on ALL available supervised rows, then
predict the price `horizon` days after the latest observed date. The prediction
is always a RANGE, never a bare point (Blueprint §5): the band half-width is the
model's own validation MAPE (pulled from model_runs), so the interval reflects how
wrong the model has actually been. Confidence = the validated directional accuracy.

Run:
    python -m app.modules.forecast.predict            # preview
    python -m app.modules.forecast.predict --commit   # write predictions rows
"""

import sys
import warnings

from sqlalchemy import select
from xgboost import XGBRegressor

from app.core.db import SessionLocal, init_db
from app.core.models import ModelRun, Prediction, SupportedPair
from app.modules.forecast import features as F
from app.modules.forecast.train import HORIZONS, XGB_PARAMS

warnings.filterwarnings("ignore")


def _latest_metrics(session, pair_id: int, horizon: int):
    """Most recent (mape, directional_accuracy) for this pair+horizon, if trained."""
    run = session.scalars(
        select(ModelRun).where(ModelRun.pair_id == pair_id,
                               ModelRun.version == f"h{horizon}-v1")
        .order_by(ModelRun.trained_at.desc())
    ).first()
    if run is None:
        return None, None
    return run.mape, run.directional_accuracy


def predict_pair(session, pair: SupportedPair, commit: bool) -> list[dict]:
    raw = F.load_series(session, pair.crop_id, pair.mandi_id)
    if raw.empty:
        return []
    feat = F.add_features(raw)
    usable = feat.dropna(subset=F.FEATURE_COLS)
    if usable.empty:
        return []
    latest = usable.iloc[[-1]]                 # newest row with full features
    latest_date = latest.index[-1]
    current_price = float(latest["modal_price"].iloc[-1])

    results = []
    for h in HORIZONS:
        sup = F.build_supervised(feat, h)
        if len(sup) < 60:
            continue
        model = XGBRegressor(**XGB_PARAMS)
        model.fit(sup[F.FEATURE_COLS], sup["target"])
        pred_modal = float(model.predict(latest[F.FEATURE_COLS])[0])

        mape, da = _latest_metrics(session, pair.id, h)
        band = (mape or 5.0) / 100.0
        pred_min = round(pred_modal * (1 - band), 0)
        pred_max = round(pred_modal * (1 + band), 0)
        confidence = round((da or 50.0) / 100.0, 3)
        target_date = (latest_date + __import__("pandas").Timedelta(days=h)).date()
        drivers = {k: round(float(v), 3) for k, v in sorted(
            zip(F.FEATURE_COLS, model.feature_importances_), key=lambda t: -t[1])[:5]}

        rec = dict(pair=pair, horizon=h, current_price=current_price,
                   from_date=latest_date.date(), target_date=target_date,
                   predicted_modal=round(pred_modal, 0), predicted_min=pred_min,
                   predicted_max=pred_max, confidence=confidence, mape=mape,
                   directional_accuracy=da, drivers=drivers)
        results.append(rec)

        if commit:
            session.add(Prediction(
                pair_id=pair.id, model_run_id=None, target_date=target_date,
                horizon_days=h, predicted_modal=round(pred_modal, 0),
                predicted_min=pred_min, predicted_max=pred_max,
                confidence=confidence, drivers=drivers))
    if commit:
        session.commit()
    return results


def run(commit: bool = False) -> None:
    init_db()
    with SessionLocal() as session:
        pairs = session.scalars(
            select(SupportedPair).where(SupportedPair.is_active.is_(True))).all()
        print(f"Generating forecasts for {len(pairs)} active pairs "
              f"({'writing' if commit else 'preview'})...\n")
        for pair in pairs:
            recs = predict_pair(session, pair, commit)
            if not recs:
                print(f"  {pair.crop.name} @ {pair.mandi.name}: not enough data.")
                continue
            head = recs[0]
            print(f"  {pair.crop.name} @ {pair.mandi.name} ({pair.mandi.district})  "
                  f"today(={head['from_date']})=Rs{head['current_price']:.0f}")
            for r in recs:
                move = (r["predicted_modal"] - r["current_price"]) / r["current_price"] * 100
                print(f"      t+{r['horizon']:>2} ({r['target_date']}): "
                      f"Rs{r['predicted_min']:.0f}-{r['predicted_max']:.0f} "
                      f"(modal Rs{r['predicted_modal']:.0f}, {move:+.1f}%)  "
                      f"conf={r['confidence']:.0%}")
        if commit:
            print("\n-> predictions written.")
        else:
            print("\nPreview only — re-run with --commit to write predictions rows.")


if __name__ == "__main__":
    run(commit="--commit" in sys.argv[1:])
