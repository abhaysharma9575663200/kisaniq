"""KisanIQ feature catalog — the single source of truth for the public site.

Each feature carries an honest status so the website never over-claims:
  * LIVE     — working in the product today
  * BUILDING — in active development this sprint
  * PLANNED  — designed, reserved in schema, code hook stubbed (see future.py)

`competitor` names who in the market does this today, so the site can show where
KisanIQ already leads (price intelligence = whitespace) and where it will catch up.
`hook` links a PLANNED feature to its future-integration stub in future.py.
"""

LIVE, BUILDING, PLANNED = "LIVE", "BUILDING", "PLANNED"

# layer: "market" (sell-side intelligence, our core) or "agri" (grow-side, V2)
FEATURES = [
    # --- Market Intelligence — our whitespace, mostly LIVE ---
    dict(code="F1", name="ML price forecast (t+7 / t+14)", layer="market", status=LIVE,
         desc="XGBoost predicts each mandi's modal price 7 and 14 days out, with a range and confidence.",
         competitor="Nobody — this is the whitespace", hook=None),
    dict(code="F2", name="Sell / Wait / Hold decision", layer="market", status=LIVE,
         desc="A threshold rule turns the forecast into one clear action, worded simply and hedged.",
         competitor="Nobody offers timing as a decision", hook=None),
    dict(code="F3", name="Cross-mandi comparison (net of transport)", layer="market", status=LIVE,
         desc="Compare the same crop across nearby mandis — and (soon) net of fuel + transport per quintal.",
         competitor="AGMARKNET (manual only)", hook="transport_net"),
    dict(code="F4", name="Mandi price tracking", layer="market", status=LIVE,
         desc="Daily AGMARKNET prices for every candidate crop×mandi across the launch region.",
         competitor="AgroStar, IFFCO Kisan, Gramophone", hook=None),
    dict(code="F5", name="Transparency: confidence + proven accuracy", layer="market", status=LIVE,
         desc="Every call shows confidence and our validated directional accuracy — and we log predicted-vs-actual.",
         competitor="Nobody publishes accuracy", hook=None),
    dict(code="F6", name="Weekly advisory on WhatsApp", layer="market", status=BUILDING,
         desc="The decision delivered to the farmer on WhatsApp — no app install, no data cost.",
         competitor="ICAR (broadcast only)", hook="whatsapp_send"),
    dict(code="F7", name="Voice advisory (Hindi / Hinglish)", layer="market", status=BUILDING,
         desc="The same advice as a spoken voice note, for farmers who prefer listening.",
         competitor="IFFCO Kisan (audio clips)", hook="voice_tts"),
    dict(code="F8", name="Farmer registration (web + WhatsApp)", layer="market", status=BUILDING,
         desc="Sign up in 30 seconds by phone — web form now, WhatsApp chat flow next.",
         competitor="All apps require install", hook=None),
    dict(code="F9", name="Weather Intelligence", layer="market", status=LIVE,
         desc="Live 7-day farm forecast (Open-Meteo, free) with agronomy hints; feeds the price model next.",
         competitor="AgroStar, IFFCO Kisan, Plantix", hook="weather"),

    # --- Agri Intelligence — grow-side V2 ---
    dict(code="F10", name="Leaf-health pre-check (photo)", layer="agri", status=BUILDING,
         desc="Upload a leaf photo → free on-device green/yellow/brown stress analysis. Full CNN diagnosis next.",
         competitor="Plantix (400+ diseases)", hook="disease_detect"),
    dict(code="F11", name="Yield prediction", layer="agri", status=PLANNED,
         desc="Estimate your harvest (range × price = expected income) from crop, area, sowing + weather.",
         competitor="Cropin, SatSure", hook="yield_predict"),
    dict(code="F12", name="Soil report → fertiliser plan", layer="agri", status=LIVE,
         desc="Enter your Soil Health Card ratings → exact Urea/DAP/MOP amounts + schedule from "
              "ICAR norms (numbers from tables, never a model). SHC photo-scan reserved; pesticide KVK-gated.",
         competitor="Plantix (fertiliser calc), IFFCO", hook="soil_plan"),
    dict(code="F13", name="Personalised crop calendar", layer="agri", status=LIVE,
         desc="Stage-wise schedule for your crop from sowing to harvest, adjusted to local "
              "weather, with a sell/wait call at maturity.",
         competitor="BharatAgri", hook=None),
    dict(code="F14", name="Ask an agri-doctor", layer="agri", status=PLANNED,
         desc="Chat / voice with an agronomist when the model isn't sure — routes to KVK.",
         competitor="BharatAgri, AgroStar, IFFCO", hook="agri_doctor"),

    # --- Phase 2 — schemes & finance (LIVE, free) ---
    dict(code="F18", name="Government schemes + eligibility", layer="agri", status=LIVE,
         desc="Shortlist central schemes (PM-KISAN, PMFBY, KCC…) by land & crop, with official links.",
         competitor="myScheme, IFFCO Kisan", hook=None),
    dict(code="F19", name="Finance: income & loan calculators", layer="agri", status=LIVE,
         desc="Expected income from the live forecast + a KCC crop-loan EMI calculator.",
         competitor="DeHaat, Gramophone (credit)", hook="credit_insurance"),
    dict(code="F20", name="Farm management (fields + profit ledger)", layer="agri", status=LIVE,
         desc="Track your fields, log expenses & income, see net profit per season.",
         competitor="Cropin (enterprise), IFFCO Kisan", hook=None),
    dict(code="F21", name="Farmer community + knowledge library", layer="agri", status=LIVE,
         desc="Ask questions, share tips & success stories, read crop-wise how-tos.",
         competitor="AgroStar Krishi Charcha, Plantix community", hook=None),

    # --- Marketplace / fintech — Phase-2 B2B, PLANNED ---
    dict(code="F15", name="Marketplace (inputs + produce board)", layer="market_ext", status=LIVE,
         desc="Reference input prices + a free produce buyer-seller board. Dealer ordering is Phase-2 partner work.",
         competitor="AgroStar, DeHaat, Gramophone", hook="input_marketplace"),
    dict(code="F16", name="Ask an expert (consultation)", layer="market_ext", status=LIVE,
         desc="Book an async question to a KVK/agronomist; live voice/video calls coming.",
         competitor="BharatAgri, AgroStar, IFFCO", hook="agri_doctor"),
    dict(code="F22", name="Research & data portal", layer="market_ext", status=LIVE,
         desc="Open analytics: price trends, model accuracy, downloadable CSV datasets.",
         competitor="Cropin (enterprise only)", hook=None),
    dict(code="F23", name="Predictive insights (cross-pair)", layer="market_ext", status=LIVE,
         desc="Best sell opportunity, volatility risk & income leaderboard across all mandis.",
         competitor="Cropin Intelligence", hook=None),
    dict(code="F24", name="Voice (free browser TTS + speech input)", layer="market_ext", status=LIVE,
         desc="Listen to advisories and speak to the AI assistant — free Web Speech API.",
         competitor="IFFCO Kisan (audio)", hook="voice_tts"),
    dict(code="F25", name="Satellite crop intelligence (NDVI)", layer="market_ext", status=PLANNED,
         desc="Sentinel-2 crop-health maps and stress zones per field.",
         competitor="Cropin, SatSure, Fasal", hook="satellite"),
    dict(code="F17", name="Credit & crop insurance", layer="market_ext", status=PLANNED,
         desc="Warehouse-receipt finance and insurance, powered by the trust + data flywheel.",
         competitor="DeHaat, Gramophone", hook="credit_insurance"),
    dict(code="F26", name="Partner Portal (mandi + factory)", layer="market_ext", status=LIVE,
         desc="Role-based B2B portal: mandi owners post prices/arrivals (supplements AGMARKNET + "
              "feeds forecasts), factory buyers post demand shown to farmers as a buy-side signal.",
         competitor="eNAM (mandi entry), Bijak / Ninjacart / DeHaat (buyer linkage)", hook="market_linkage"),
]

LAYER_LABELS = {
    "market": "Market Intelligence — when & where to sell",
    "agri": "Agri Intelligence — how to grow more (V2)",
    "market_ext": "Marketplace & Fintech (Phase 2)",
}

STATUS_ORDER = {LIVE: 0, BUILDING: 1, PLANNED: 2}


def by_layer() -> dict:
    out: dict[str, list] = {}
    for f in FEATURES:
        out.setdefault(f["layer"], []).append(f)
    for feats in out.values():
        feats.sort(key=lambda f: STATUS_ORDER[f["status"]])
    return out


def counts() -> dict:
    return {s: sum(1 for f in FEATURES if f["status"] == s) for s in (LIVE, BUILDING, PLANNED)}
