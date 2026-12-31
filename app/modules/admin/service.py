"""Read-only data layer for the admin dashboard.

Everything here is fast DB reads (no model training) so the page loads instantly:
KPIs, per-pair overview with the latest stored forecast + decision, and data health.
The SELL/WAIT/HOLD call is recomputed from the STORED prediction + latest price via
the same advisory.engine used everywhere else, so the dashboard can't drift from
what a farmer would be told.
"""

from datetime import date

from sqlalchemy import func, select

from app.core.models import (Crop, Farmer, Mandi, ModelRun, Prediction,
                             PriceHistory, SupportedPair)
from app.modules.advisory import engine


def _latest_price(session, crop_id: int, mandi_id: int):
    row = session.execute(
        select(PriceHistory.modal_price, PriceHistory.price_date)
        .where(PriceHistory.crop_id == crop_id, PriceHistory.mandi_id == mandi_id)
        .order_by(PriceHistory.price_date.desc()).limit(1)
    ).first()
    return (float(row.modal_price), row.price_date) if row else (None, None)


def _history_days(session, crop_id: int, mandi_id: int) -> int:
    return session.scalar(
        select(func.count(func.distinct(PriceHistory.price_date)))
        .where(PriceHistory.crop_id == crop_id, PriceHistory.mandi_id == mandi_id)) or 0


def _latest_metric(session, pair_id: int, horizon: int):
    run = session.scalars(
        select(ModelRun).where(ModelRun.pair_id == pair_id,
                               ModelRun.version == f"h{horizon}-v1")
        .order_by(ModelRun.trained_at.desc())).first()
    return (run.mape, run.directional_accuracy) if run else (None, None)


def _latest_prediction(session, pair_id: int, horizon: int):
    return session.scalars(
        select(Prediction).where(Prediction.pair_id == pair_id,
                                 Prediction.horizon_days == horizon)
        .order_by(Prediction.predicted_at.desc())).first()


def get_kpis(session) -> dict:
    runs = session.scalars(select(ModelRun)).all()
    das = [r.directional_accuracy for r in runs if r.directional_accuracy is not None]
    mapes = [r.mape for r in runs if r.mape is not None]
    return dict(
        active_pairs=session.scalar(
            select(func.count()).select_from(SupportedPair)
            .where(SupportedPair.is_active.is_(True))) or 0,
        farmers=session.scalar(select(func.count()).select_from(Farmer)) or 0,
        price_rows=session.scalar(select(func.count()).select_from(PriceHistory)) or 0,
        latest_data=session.scalar(select(func.max(PriceHistory.price_date))),
        predictions=session.scalar(select(func.count()).select_from(Prediction)) or 0,
        avg_da=round(sum(das) / len(das), 1) if das else None,
        avg_mape=round(sum(mapes) / len(mapes), 2) if mapes else None,
        model_runs=len(runs),
    )


def get_pairs(session) -> list[dict]:
    pairs = session.scalars(
        select(SupportedPair).where(SupportedPair.is_active.is_(True))
        .order_by(SupportedPair.id)).all()
    today = date.today()
    out = []
    for p in pairs:
        price, price_date = _latest_price(session, p.crop_id, p.mandi_id)
        hist = _history_days(session, p.crop_id, p.mandi_id)
        stale = (today - price_date).days if price_date else None
        row = dict(id=p.id, crop=p.crop.name, mandi=p.mandi.name,
                   district=p.mandi.district, reporting_pct=p.reporting_pct,
                   price=price, price_date=price_date, stale_days=stale,
                   history_days=hist, horizons=[])
        for h in (7, 14):
            mape, da = _latest_metric(session, p.id, h)
            pred = _latest_prediction(session, p.id, h)
            hz = dict(h=h, mape=mape, da=da, pred=None)
            if pred and price:
                d = engine.decide(
                    current_price=price, predicted_modal=pred.predicted_modal,
                    predicted_min=pred.predicted_min, predicted_max=pred.predicted_max,
                    confidence=pred.confidence or 0.5, horizon_days=h, history_days=hist)
                hz["pred"] = dict(
                    modal=pred.predicted_modal, lo=pred.predicted_min,
                    hi=pred.predicted_max, conf=pred.confidence,
                    target=pred.target_date, actual=pred.actual_modal_price,
                    state=d.state, move=round(d.expected_move_pct, 1))
            row["horizons"].append(hz)
        out.append(row)
    return out


def get_data_health(session) -> list[dict]:
    rows = session.execute(
        select(Crop.name, func.count(PriceHistory.id),
               func.count(func.distinct(PriceHistory.mandi_id)),
               func.max(PriceHistory.price_date))
        .join(PriceHistory, PriceHistory.crop_id == Crop.id)
        .group_by(Crop.name).order_by(func.count(PriceHistory.id).desc())
    ).all()
    return [dict(crop=r[0], rows=r[1], mandis=r[2], latest=r[3]) for r in rows]
