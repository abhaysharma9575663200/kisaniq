"""Task-oriented tool pages for the nav ribbon.

Each entry is one clear farmer task (like the sections AgroStar / IFFCO Kisan /
Plantix put in their menus). LIVE tools link to their real page; PLANNED tools get
a professional 'coming soon' landing that is honest about status and shows the
reserved integration (provider / function / table) via future.py — so the ribbon
is complete without pretending unbuilt features work.
"""

from app.modules.public.future import HOOKS

# The ribbon, in order. status: LIVE | BUILDING | PLANNED. href overrides slug page.
RIBBON = [
    dict(slug="prices",      icon="📈", label="Live Prices",   status="LIVE",     href="/prices"),
    dict(slug="disease",     icon="🩺", label="Plant Disease", status="PLANNED",  href="/tool/disease"),
    dict(slug="weather",     icon="🌦️", label="Weather",       status="PLANNED",  href="/tool/weather"),
    dict(slug="advisory",    icon="🌱", label="Crop Advisory", status="PLANNED",  href="/tool/advisory"),
    dict(slug="marketplace", icon="🛒", label="Marketplace",   status="PLANNED",  href="/tool/marketplace"),
    dict(slug="learn",       icon="📚", label="Learn",         status="PLANNED",  href="/tool/learn"),
    dict(slug="help",        icon="💬", label="Help",          status="LIVE",     href="/help"),
]

# Full landing content for PLANNED tool pages. hook -> future.py integration detail.
TOOLS = {
    "disease": dict(
        title="Plant Disease Detection", icon="🩺", status="PLANNED", hook="disease_detect",
        tagline="Snap a photo of a sick crop and get the disease, severity and treatment in seconds — in Hindi, on WhatsApp.",
        competitor="Plantix (400+ diseases), AgroStar Agri-Doctor",
        points=[
            "Take or upload a photo of the affected leaf, stem or fruit",
            "AI names the disease with a confidence score and marks the affected area",
            "Get organic + chemical treatment options, dosage KVK-gated for safety",
            "Routes to a nearby KVK / agri-expert when the model is unsure",
            "Covers the top ~10 Madhya Pradesh crops at launch",
        ]),
    "weather": dict(
        title="Weather Intelligence", icon="🌦️", status="PLANNED", hook="weather",
        tagline="Farm-level rain, temperature and heat/flood alerts — folded straight into your price advisory.",
        competitor="AgroStar (AccuWeather), IFFCO Kisan (IMD), Plantix",
        points=[
            "7-day forecast for your exact village, not just the district",
            "Rain, heatwave and wind alerts before they hit your crop",
            "Weather becomes a feature in the price model — better sell/wait calls",
            "Best-time-to-spray / harvest guidance",
        ]),
    "advisory": dict(
        title="Crop Advisory & Calendar", icon="🌱", status="PLANNED", hook="crop_calendar",
        tagline="A personalised, stage-wise schedule for your crop — sowing to harvest — plus a soil-report fertiliser plan.",
        competitor="BharatAgri (crop calendar), Gramophone, IFFCO Kisan",
        points=[
            "Stage-wise plan tailored to your crop, sowing date and region",
            "Soil Health Card upload → safe ICAR-sourced fertiliser plan",
            "Nutrient & irrigation timing reminders on WhatsApp",
            "Ask an agri-doctor by chat / voice when you need a human",
        ]),
    "marketplace": dict(
        title="Marketplace & Selling", icon="🛒", status="PLANNED", hook="input_marketplace",
        tagline="Buy genuine inputs at fair prices, and connect to mandi owners, factories and warehouses to sell.",
        competitor="AgroStar, DeHaat, Gramophone (inputs); DeHaat, IFFCO (linkage)",
        points=[
            "Genuine seeds, nutrition and crop-protection at transparent prices",
            "Buyer–seller linkage via the Partner Portal (mandi / factory / warehouse)",
            "Later: credit, crop insurance and warehouse-receipt finance",
            "Powered by the trust + data flywheel from the advisory product",
        ]),
    "satellite": dict(
        title="Satellite Crop Intelligence", icon="🛰️", status="PLANNED", hook="satellite",
        tagline="See your field's health from space — NDVI crop-vigour maps and stress zones from Sentinel-2.",
        competitor="Cropin, SatSure, Fasal",
        points=[
            "Free Sentinel-2 imagery (10 m) turned into a crop-health (NDVI) map",
            "Spot stressed zones before they're visible from the ground",
            "Feeds yield prediction and irrigation timing",
            "Track greenness through the season vs the district average",
        ]),
    "soil": dict(
        title="Soil Health Card photo-scan", icon="🧪", status="PLANNED", hook="soil_plan",
        tagline="Snap a photo of your Soil Health Card and we'll read the numbers for you — "
                "the fertiliser plan itself is already live at /soil (enter the ratings manually).",
        competitor="Plantix (fertiliser calc), IFFCO Kisan",
        points=[
            "Live now: enter Low/Medium/High from your card → exact Urea/DAP/MOP plan",
            "Coming: auto-read the card from a photo (OCR) so there's nothing to type",
            "All doses from ICAR / Soil Health Card tables — never a model guess",
            "Pesticide dosage stays KVK-gated; plant-protection routes to an expert",
        ]),
    "learn": dict(
        title="Learn — Knowledge Library", icon="📚", status="PLANNED", hook="agri_doctor",
        tagline="Short how-to articles, voice explainers and a farmer community — in your language.",
        competitor="AgroStar Krishi Charcha, IFFCO Gyan Bhandar, Plantix community",
        points=[
            "Crop-wise best-practice guides, readable and as voice notes",
            "Ask questions and learn from nearby farmers and experts",
            "Government scheme explainers and eligibility help",
            "Works in Hindi / Hinglish, low-data friendly",
        ]),
}


def tool_context(slug: str) -> dict | None:
    t = TOOLS.get(slug)
    if not t:
        return None
    hook = HOOKS.get(t.get("hook") or "")
    integration = None
    if hook:
        integration = dict(provider=hook.provider, implements=hook.signature,
                           reserved_table=hook.reserved_table, key=hook.key)
    return {**t, "slug": slug, "integration": integration}
