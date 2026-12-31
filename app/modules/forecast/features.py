"""Feature engineering for one crop x mandi pair.

Turns the raw daily price_history rows into a continuous, gap-filled daily series
with the features an XGBoost price model needs: lags, rolling stats, seasonality,
arrivals, momentum. Gaps of <=3 days are linearly interpolated and flagged
(is_imputed, per Blueprint §7); longer gaps are left as NaN so we never invent a
week of prices — training rows that depend on a long gap are simply dropped.

Prices are Rs/quintal (modal). All feature values use only PAST information as of
each date, so there is no look-ahead leak; the future target is added separately
by build_supervised() for a given horizon.
"""

import numpy as np
import pandas as pd
from sqlalchemy import select

from app.core.models import PriceHistory

MAX_GAP_FILL_DAYS = 3
LAGS = (1, 2, 3, 7, 14)
ROLL_WINDOWS = (7, 14, 30)


def load_series(session, crop_id: int, mandi_id: int) -> pd.DataFrame:
    """Daily modal price + arrivals for one pair, one row per calendar day.

    Multiple varieties on the same day are collapsed to the mean modal price.
    Returns a DataFrame indexed by continuous daily DatetimeIndex with an
    `is_imputed` flag on gap-filled days."""
    rows = session.execute(
        select(PriceHistory.price_date, PriceHistory.modal_price, PriceHistory.arrivals_qtl)
        .where(PriceHistory.crop_id == crop_id, PriceHistory.mandi_id == mandi_id)
        .order_by(PriceHistory.price_date)
    ).all()
    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows, columns=["price_date", "modal_price", "arrivals_qtl"])
    df["price_date"] = pd.to_datetime(df["price_date"])
    # Postgres NUMERIC/None comes back as Decimal/object — force float for math.
    df["modal_price"] = pd.to_numeric(df["modal_price"], errors="coerce")
    df["arrivals_qtl"] = pd.to_numeric(df["arrivals_qtl"], errors="coerce")
    # Collapse duplicate (multi-variety) days to a single modal price.
    df = df.groupby("price_date", as_index=False).agg(
        modal_price=("modal_price", "mean"),
        arrivals_qtl=("arrivals_qtl", "mean"),
    )
    df = df.set_index("price_date").sort_index()

    # Reindex to a continuous daily calendar so lags are true calendar lags.
    full = pd.date_range(df.index.min(), df.index.max(), freq="D")
    df = df.reindex(full)
    df["is_imputed"] = df["modal_price"].isna()

    # Fill only short gaps (<=3 days); leave longer gaps as NaN.
    df["modal_price"] = df["modal_price"].interpolate(
        method="linear", limit=MAX_GAP_FILL_DAYS, limit_area="inside")
    df["arrivals_qtl"] = df["arrivals_qtl"].interpolate(
        method="linear", limit=MAX_GAP_FILL_DAYS, limit_area="inside")
    # Any day still NaN was part of a long gap -> not a real observation.
    df["is_imputed"] = df["is_imputed"] & df["modal_price"].notna()
    df.index.name = "date"
    return df


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """Add lag / rolling / seasonality / arrivals / momentum features (past-only)."""
    out = df.copy()
    price = out["modal_price"]

    for lag in LAGS:
        out[f"lag_{lag}"] = price.shift(lag)
    for w in ROLL_WINDOWS:
        out[f"roll_mean_{w}"] = price.shift(1).rolling(w).mean()
        out[f"roll_std_{w}"] = price.shift(1).rolling(w).std()
    # Momentum: recent % change (uses only past values).
    out["mom_7"] = price.shift(1) / price.shift(8) - 1.0
    out["mom_14"] = price.shift(1) / price.shift(15) - 1.0
    # Arrivals (supply pressure) — log1p to tame the skew.
    out["arrivals_log"] = np.log1p(out["arrivals_qtl"].fillna(0.0))
    out["arrivals_roll7"] = out["arrivals_log"].shift(1).rolling(7).mean()
    # Seasonality — cyclical encodings so Dec and Jan are neighbours.
    doy = out.index.dayofyear
    out["dow"] = out.index.dayofweek
    out["month"] = out.index.month
    out["sin_doy"] = np.sin(2 * np.pi * doy / 365.25)
    out["cos_doy"] = np.cos(2 * np.pi * doy / 365.25)
    return out


FEATURE_COLS = (
    [f"lag_{l}" for l in LAGS]
    + [f"roll_mean_{w}" for w in ROLL_WINDOWS]
    + [f"roll_std_{w}" for w in ROLL_WINDOWS]
    + ["mom_7", "mom_14", "arrivals_log", "arrivals_roll7",
       "dow", "month", "sin_doy", "cos_doy"]
)


def build_supervised(df_feat: pd.DataFrame, horizon: int) -> pd.DataFrame:
    """Attach the future target (modal price at t+horizon) and drop rows with NaNs.

    `current_price` (P_t) is kept so directional accuracy can be scored:
    the decision is 'will price at t+h be above or below today's price?'."""
    d = df_feat.copy()
    d["current_price"] = d["modal_price"]
    d["target"] = d["modal_price"].shift(-horizon)
    needed = FEATURE_COLS + ["current_price", "target"]
    d = d.dropna(subset=needed)
    return d
