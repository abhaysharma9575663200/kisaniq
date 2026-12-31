"""Finance tools — expected income from OUR live forecast, plus a crop-loan estimate.

Income uses the same predicted price band the farmer already trusts, so the money
number is consistent with the advisory (never a made-up figure). Loan uses the KCC
subvented rate as a default. Pure arithmetic — free and instant.
"""

from app.modules.public import service

KCC_RATE = 4.0  # % effective with interest subvention


def income_options(session):
    """Dropdown options = our active pairs with a live price."""
    rows = service.live_prices(session)
    return [dict(key=f"{r['crop']}|{r['mandi']}", crop=r["crop"], mandi=r["mandi"],
                 price=r["price"], lo=r["lo"], hi=r["hi"], decision=r["decision"])
            for r in rows if r["price"]]


def estimate_income(session, pair_key: str, quintals: float) -> dict | None:
    rows = income_options(session)
    row = next((r for r in rows if r["key"] == pair_key), None)
    if not row or quintals <= 0:
        return None
    lo = row["lo"] or row["price"]
    hi = row["hi"] or row["price"]
    return dict(
        crop=row["crop"], mandi=row["mandi"], quintals=quintals,
        price_today=row["price"], band=(lo, hi), decision=row["decision"],
        income_today=round(row["price"] * quintals),
        income_low=round(lo * quintals), income_high=round(hi * quintals),
        note="7-day forecast income range × your quantity. Estimate, not a guarantee.")


def loan_emi(principal: float, annual_rate: float, months: int) -> dict:
    r = (annual_rate / 100) / 12
    if r == 0:
        emi = principal / months
    else:
        emi = principal * r * (1 + r) ** months / ((1 + r) ** months - 1)
    total = emi * months
    return dict(principal=round(principal), rate=annual_rate, months=months,
                emi=round(emi), total=round(total), interest=round(total - principal))
