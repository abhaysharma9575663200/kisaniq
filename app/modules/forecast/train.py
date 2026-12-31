"""Train + validate a price model for one crop x mandi pair.

Pipeline (Blueprint §6): build features -> time-split holdout -> score three models
on the SAME test window so the comparison is honest:
  * naive     — persistence (price at t+h = price today). The bar XGBoost must beat.
  * prophet   — trend + seasonality baseline (the locked baseline model).
  * xgboost   — the primary model.

Headline metrics:
  * MAPE                  — mean abs % error on the held-out t+h price.
  * directional accuracy  — % of times we got the SELL/WAIT direction right
                            (price at t+h above vs below today's price). This
                            matters more than MAPE for a sell/wait product.

Run:
    python -m app.modules.forecast.train                      # Wheat @ Gohad, h=7 & 14
    python -m app.modules.forecast.train "Mustard" "Lashkar"  # another pair
    python -m app.modules.forecast.train --all                # every active pair
    python -m app.modules.forecast.train --commit             # also write model_runs

Nothing is written to the DB unless --commit is passed.
"""

import logging
import sys
import warnings

import numpy as np
import pandas as pd
from sqlalchemy import select
from xgboost import XGBRegressor

from app.core.db import SessionLocal, init_db
from app.core.models import Crop, Mandi, ModelRun, SupportedPair
from app.modules.forecast import features as F

warnings.filterwarnings("ignore")
for noisy in ("cmdstanpy", "prophet"):
    logging.getLogger(noisy).setLevel(logging.CRITICAL)

HORIZONS = (7, 14)
TEST_FRACTION = 0.2      # last 20% of the series = holdout
MIN_TEST_DAYS = 20
# Regularized params. On ~150-row series the old (n=400, depth=4) config overfit;
# these were chosen by walk-forward cross-validation (5 expanding folds/pair) which
# showed ~5% lower MAPE and steadier directional accuracy vs the deeper model.
# Shallower trees + min_child_weight/gamma/reg_lambda curb over-fitting to noise.
XGB_PARAMS = dict(n_estimators=300, max_depth=3, learning_rate=0.03,
                  subsample=0.8, colsample_bytree=0.8,
                  min_child_weight=5, reg_lambda=2.0, gamma=0.5, random_state=42)


def _mape(actual, pred) -> float:
    actual, pred = np.asarray(actual, float), np.asarray(pred, float)
    ok = actual != 0
    return float(np.mean(np.abs((actual[ok] - pred[ok]) / actual[ok])) * 100)


def _directional(current, actual, pred) -> float:
    """% of rows where predicted direction (up/down vs today) matches reality."""
    current, actual, pred = map(lambda x: np.asarray(x, float), (current, actual, pred))
    return float(np.mean((pred > current) == (actual > current)) * 100)


def _prophet_baseline(train_df: pd.DataFrame, target_dates: pd.DatetimeIndex):
    """Single-fit Prophet on the train series; predict the level at each target date."""
    from prophet import Prophet
    ts = train_df.reset_index()[["date", "modal_price"]].rename(
        columns={"date": "ds", "modal_price": "y"})
    m = Prophet(daily_seasonality=False, weekly_seasonality=True, yearly_seasonality=True)
    m.fit(ts)
    future = pd.DataFrame({"ds": target_dates})
    return m.predict(future).set_index("ds")["yhat"].values


def evaluate_pair(session, crop: Crop, mandi: Mandi, commit: bool = False) -> None:
    print(f"\n=== {crop.name} @ {mandi.name} ({mandi.district}) ===")
    raw = F.load_series(session, crop.id, mandi.id)
    if raw.empty:
        print("  no data.")
        return
    span = (raw.index.max() - raw.index.min()).days + 1
    imputed = int(raw["is_imputed"].sum())
    print(f"  series: {raw['modal_price'].notna().sum()} days over {span} calendar days "
          f"({imputed} gap-filled), {raw.index.min().date()}..{raw.index.max().date()}")

    feat = F.add_features(raw)
    pair = session.scalar(
        select(SupportedPair).where(SupportedPair.crop_id == crop.id,
                                    SupportedPair.mandi_id == mandi.id))

    for h in HORIZONS:
        sup = F.build_supervised(feat, h)
        n = len(sup)
        if n < (MIN_TEST_DAYS * 5):
            print(f"  h={h:>2}d: only {n} usable rows — skipping (need ~{MIN_TEST_DAYS*5}).")
            continue
        n_test = max(MIN_TEST_DAYS, int(n * TEST_FRACTION))
        train, test = sup.iloc[:-n_test], sup.iloc[-n_test:]

        X_tr, y_tr = train[F.FEATURE_COLS], train["target"]
        X_te, y_te = test[F.FEATURE_COLS], test["target"]
        cur_te = test["current_price"].values

        # 1) naive persistence
        naive_pred = cur_te
        # 2) xgboost
        model = XGBRegressor(**XGB_PARAMS)
        model.fit(X_tr, y_tr)
        xgb_pred = model.predict(X_te)
        # 3) prophet
        try:
            prophet_pred = _prophet_baseline(train, test.index + pd.Timedelta(days=h))
        except Exception as e:
            prophet_pred = None
            print(f"    (prophet failed: {e})")

        print(f"  h={h:>2}d  (train={len(train)}, test={n_test})   "
              f"{'model':9} {'MAPE%':>7} {'DirAcc%':>8}")
        print(f"          {'':21} {'naive':9} {_mape(y_te, naive_pred):7.2f} "
              f"{_directional(cur_te, y_te, naive_pred):8.1f}")
        if prophet_pred is not None:
            print(f"          {'':21} {'prophet':9} {_mape(y_te, prophet_pred):7.2f} "
                  f"{_directional(cur_te, y_te, prophet_pred):8.1f}")
        xgb_mape = _mape(y_te, xgb_pred)
        xgb_da = _directional(cur_te, y_te, xgb_pred)
        print(f"          {'':21} {'xgboost':9} {xgb_mape:7.2f} {xgb_da:8.1f}   <-- primary")

        # Feature-importance "why" (top drivers)
        imp = sorted(zip(F.FEATURE_COLS, model.feature_importances_),
                     key=lambda t: -t[1])[:6]
        print("          drivers:", ", ".join(f"{k}={v:.2f}" for k, v in imp))

        if commit and pair is not None:
            session.add(ModelRun(
                pair_id=pair.id, model_type="xgboost", version=f"h{h}-v1",
                mape=round(xgb_mape, 2), directional_accuracy=round(xgb_da, 1),
                params={"horizon": h, **XGB_PARAMS,
                        "train_rows": len(train), "test_rows": int(n_test)},
            ))
    if commit and pair is not None:
        session.commit()
        print("  -> model_runs written.")


def _resolve(session, crop_name: str, mandi_prefix: str):
    crop = session.scalar(select(Crop).where(Crop.name == crop_name))
    mandi = session.scalar(
        select(Mandi).where(Mandi.name.like(f"{mandi_prefix}%")))
    return crop, mandi


def run(args: list[str]) -> None:
    init_db()
    commit = "--commit" in args
    do_all = "--all" in args
    pos = [a for a in args if not a.startswith("--")]
    with SessionLocal() as session:
        if do_all:
            pairs = session.scalars(
                select(SupportedPair).where(SupportedPair.is_active.is_(True))).all()
            print(f"Training all {len(pairs)} active pairs...")
            for p in pairs:
                evaluate_pair(session, p.crop, p.mandi, commit=commit)
        else:
            crop_name = pos[0] if pos else "Wheat"
            mandi_prefix = pos[1] if len(pos) > 1 else "Gohad"
            crop, mandi = _resolve(session, crop_name, mandi_prefix)
            if not crop or not mandi:
                print(f"Could not resolve {crop_name} @ {mandi_prefix} "
                      f"(crop={bool(crop)}, mandi={bool(mandi)}).")
                return
            evaluate_pair(session, crop, mandi, commit=commit)


if __name__ == "__main__":
    run(sys.argv[1:])
