"""Predictive Insights — cross-pair intelligence from the live forecasts (Phase 4).

Turns the per-pair forecasts into portfolio-level answers a farmer/FPO actually asks:
where's the best opportunity this week, which crop is most volatile (risk), and what
income each pair implies for a standard load. All derived from real model output.
"""

from app.modules.public import service

STD_QTL = 10  # standard load for the income leaderboard


def compute(session) -> dict:
    rows = [r for r in service.live_prices(session) if r["price"]]

    # Best opportunities: WAIT with biggest upside, SELL with biggest downside avoided.
    upside = sorted([r for r in rows if r["decision"] == "WAIT"],
                    key=lambda r: -(r["move"] or 0))
    downside = sorted([r for r in rows if r["decision"] == "SELL"],
                      key=lambda r: (r["move"] or 0))

    # Volatility proxy: width of the forecast band as % of price.
    for r in rows:
        if r["lo"] and r["hi"] and r["price"]:
            r["band_pct"] = round((r["hi"] - r["lo"]) / r["price"] * 100, 1)
        else:
            r["band_pct"] = None
    volatility = sorted([r for r in rows if r["band_pct"] is not None],
                        key=lambda r: -r["band_pct"])

    # Income leaderboard for a standard load.
    income = sorted(rows, key=lambda r: -(r["price"] * STD_QTL))
    income_board = [dict(crop=r["crop"], mandi=r["mandi"], price=r["price"],
                         income=round(r["price"] * STD_QTL), decision=r["decision"])
                    for r in income]

    headline = None
    if upside:
        b = upside[0]
        headline = (f"इस हफ़्ते सबसे अच्छा मौका: {b['crop']} @ {b['mandi']} — "
                    f"भाव ~{b['move']:+.1f}% चढ़ सकता है, थोड़ा रुकना फ़ायदेमंद।")
    elif downside:
        b = downside[0]
        headline = (f"सावधानी: {b['crop']} @ {b['mandi']} — भाव ~{abs(b['move']):.1f}% "
                    f"गिर सकता है, जल्दी बेचना बेहतर।")
    else:
        headline = "इस हफ़्ते भाव ज़्यादातर स्थिर — अपनी सुविधा से बेचें।"

    return dict(headline=headline, upside=upside[:3], downside=downside[:3],
                volatility=volatility, income_board=income_board, std_qtl=STD_QTL)
