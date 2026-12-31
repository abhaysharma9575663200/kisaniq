"""Research portal — real analytics over KisanIQ's own data (free, no external calls).

Everything here is computed from our DB: price trends, model accuracy (predicted vs
actual once settled), volatility, and downloadable CSVs. This is the funder / FPO /
researcher view — proof the data flywheel is real.
"""

import csv
import io
from datetime import date, timedelta

from sqlalchemy import func, select

from app.core.models import Crop, Mandi, ModelRun, Prediction, PriceHistory, SupportedPair


def overview(session) -> dict:
    runs = session.scalars(select(ModelRun)).all()
    das = [r.directional_accuracy for r in runs if r.directional_accuracy is not None]
    mapes = [r.mape for r in runs if r.mape is not None]
    settled = session.scalar(select(func.count()).select_from(Prediction)
                             .where(Prediction.actual_modal_price.is_not(None))) or 0
    return dict(
        pairs=session.scalar(select(func.count()).select_from(SupportedPair)
                             .where(SupportedPair.is_active.is_(True))) or 0,
        price_rows=session.scalar(select(func.count()).select_from(PriceHistory)) or 0,
        predictions=session.scalar(select(func.count()).select_from(Prediction)) or 0,
        settled=settled, model_runs=len(runs),
        avg_da=round(sum(das) / len(das), 1) if das else None,
        avg_mape=round(sum(mapes) / len(mapes), 2) if mapes else None,
        date_range=_date_range(session))


def _date_range(session):
    lo = session.scalar(select(func.min(PriceHistory.price_date)))
    hi = session.scalar(select(func.max(PriceHistory.price_date)))
    return (lo, hi)


def pair_trends(session, days: int = 60) -> list[dict]:
    """Recent modal-price series per active pair, for sparklines."""
    pairs = session.scalars(
        select(SupportedPair).where(SupportedPair.is_active.is_(True))).all()
    hi = session.scalar(select(func.max(PriceHistory.price_date)))
    if not hi:
        return []
    lo = hi - timedelta(days=days)
    out = []
    for p in pairs:
        rows = session.execute(
            select(PriceHistory.price_date, PriceHistory.modal_price)
            .where(PriceHistory.crop_id == p.crop_id, PriceHistory.mandi_id == p.mandi_id,
                   PriceHistory.price_date >= lo)
            .order_by(PriceHistory.price_date)).all()
        series = [float(r.modal_price) for r in rows if r.modal_price]
        if not series:
            continue
        out.append(dict(crop=p.crop.name, mandi=p.mandi.name, district=p.mandi.district,
                        series=series, first=series[0], last=series[-1],
                        change=round((series[-1] - series[0]) / series[0] * 100, 1) if series[0] else 0,
                        lo=round(min(series)), hi=round(max(series)), n=len(series),
                        spark=_sparkline(series)))
    return out


def _sparkline(series: list[float], w: int = 240, h: int = 44) -> str:
    """SVG polyline points string, normalised to a w×h box (free inline chart)."""
    lo, hi = min(series), max(series)
    rng = (hi - lo) or 1
    n = len(series)
    step = w / max(n - 1, 1)
    pts = []
    for i, v in enumerate(series):
        x = round(i * step, 1)
        y = round(h - (v - lo) / rng * (h - 6) - 3, 1)  # pad 3px top/bottom
        pts.append(f"{x},{y}")
    return " ".join(pts)


def accuracy_rows(session) -> list[dict]:
    """Model runs (validation MAPE + directional accuracy) per pair×horizon."""
    rows = session.execute(
        select(Crop.name, Mandi.name, ModelRun.version, ModelRun.mape,
               ModelRun.directional_accuracy)
        .join(SupportedPair, SupportedPair.id == ModelRun.pair_id)
        .join(Crop, Crop.id == SupportedPair.crop_id)
        .join(Mandi, Mandi.id == SupportedPair.mandi_id)
        .order_by(Crop.name, Mandi.name)).all()
    return [dict(crop=r[0], mandi=r[1], horizon=r[2], mape=r[3], da=r[4]) for r in rows]


def prices_csv(session) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["crop", "mandi", "district", "price_date", "modal_price", "min_price",
                "max_price", "arrivals_qtl", "is_imputed", "source"])
    rows = session.execute(
        select(Crop.name, Mandi.name, Mandi.district, PriceHistory.price_date,
               PriceHistory.modal_price, PriceHistory.min_price, PriceHistory.max_price,
               PriceHistory.arrivals_qtl, PriceHistory.is_imputed, PriceHistory.source)
        .join(Crop, Crop.id == PriceHistory.crop_id)
        .join(Mandi, Mandi.id == PriceHistory.mandi_id)
        .order_by(PriceHistory.price_date.desc()).limit(20000)).all()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()


def predictions_csv(session) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["crop", "mandi", "predicted_at", "target_date", "horizon_days",
                "predicted_modal", "predicted_min", "predicted_max", "confidence",
                "actual_modal_price"])
    rows = session.execute(
        select(Crop.name, Mandi.name, Prediction.predicted_at, Prediction.target_date,
               Prediction.horizon_days, Prediction.predicted_modal, Prediction.predicted_min,
               Prediction.predicted_max, Prediction.confidence, Prediction.actual_modal_price)
        .join(SupportedPair, SupportedPair.id == Prediction.pair_id)
        .join(Crop, Crop.id == SupportedPair.crop_id)
        .join(Mandi, Mandi.id == SupportedPair.mandi_id)
        .order_by(Prediction.predicted_at.desc())).all()
    for r in rows:
        w.writerow(r)
    return buf.getvalue()
