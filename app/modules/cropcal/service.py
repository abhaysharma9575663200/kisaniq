"""Crop Advisory & Calendar — a stage-wise sowing→harvest schedule per crop.

Free and deterministic: the calendar is a small agronomy knowledge base (grounded in
standard ICAR/KVK practice for the launch region), not a model. Given a crop and the
sowing date we compute which stage the farmer is in today, what to do this week, and
how many days to harvest. Two live signals are woven in:

  * weather  — the next few days' rain/heat (from weather.service) adjust the irrigation
    and spray advice ("बारिश आ रही है — सिंचाई टालें").
  * sell-timing — once the crop is at maturity we surface OUR live Sell/Wait/Hold call
    for that crop so the grow-side loop connects to the sell-side decision.

Any pesticide/fertiliser *dosage* stays advisory-not-diagnosis and routes to KVK — we
name the task and timing, never invent a chemical dose.
"""

from datetime import date

from sqlalchemy.exc import SQLAlchemyError

from app.modules.public import service as public_service
from app.modules.weather import service as weather_service

# Each stage: window in days-after-sowing [start, end], plain-Hindi name, the key
# tasks, what to watch for, and whether the stage typically needs irrigation (used by
# the weather tie-in). Windows are approximate — real timing shifts with weather/variety.
CROPS = {
    "wheat": dict(
        name="Wheat", hindi="गेहूँ", season="Rabi (रबी)", emoji="🌾",
        sow_window="Nov – mid-Dec", duration=145,
        note="Launch crop. The Crown-Root-Initiation irrigation at ~21 days is the single "
             "most yield-critical watering — don't miss it.",
        stages=[
            dict(key="sowing", name="Sowing & germination", hindi="बुवाई व अंकुरण",
                 start=0, end=20, irrigate=True,
                 tasks=["सही गहराई (4–5 cm) पर बुवाई; बीज उपचार ज़रूर करें।",
                        "पहली सिंचाई CRI अवस्था पर ~21 दिन बाद — सबसे ज़रूरी सिंचाई।"],
                 watch="अंकुरण एक-सा न हो तो नमी/गहराई जाँचें; दीमक पर नज़र।"),
            dict(key="tillering", name="Tillering", hindi="कल्ले फूटना",
                 start=21, end=45, irrigate=True,
                 tasks=["पहली निराई-गुड़ाई; खरपतवार नियंत्रण।",
                        "मिट्टी जाँच अनुसार नाइट्रोजन की टॉप-ड्रेसिंग।"],
                 watch="चौड़ी पत्ती/घास खरपतवार; पीलापन दिखे तो पोषक कमी जाँचें।"),
            dict(key="jointing", name="Jointing / stem elongation", hindi="गाँठ बनना",
                 start=46, end=70, irrigate=True,
                 tasks=["दूसरी सिंचाई; खेत सूखने न दें।",
                        "पीला रतुआ (yellow rust) रोग पर निगरानी शुरू करें।"],
                 watch="पत्तियों पर पीली धारियाँ = रतुआ — तुरंत KVK से सलाह लें।"),
            dict(key="heading", name="Booting & heading", hindi="बाली निकलना",
                 start=71, end=95, irrigate=True,
                 tasks=["बाली-फूल अवस्था पर सिंचाई अनिवार्य — पानी की कमी न हो।",
                        "माहू/एफिड (aphid) की निगरानी बढ़ाएँ।"],
                 watch="गर्म-सूखी हवा इस समय दाना घटाती है; नमी बनाए रखें।"),
            dict(key="grainfill", name="Flowering & grain filling", hindi="दाना भरना",
                 start=96, end=120, irrigate=True,
                 tasks=["दुग्धावस्था (milk stage) पर सिंचाई — पैदावार यहीं बनती है।",
                        "कोई भी छिड़काव सुबह/शाम, विशेषज्ञ सलाह पर।"],
                 watch="पानी का तनाव अभी सबसे ज़्यादा नुकसान करता है।"),
            dict(key="harvest", name="Maturity & harvest", hindi="पकाई व कटाई",
                 start=121, end=145, irrigate=False, sell=True,
                 tasks=["कटाई से ~10 दिन पहले सिंचाई रोक दें।",
                        "दाना सख़्त व सुनहरा होने पर कटाई; फिर बेचने का फ़ैसला देखें।"],
                 watch="कटाई के समय बेमौसम बारिश से बचाव की योजना रखें।"),
        ]),
    "mustard": dict(
        name="Mustard", hindi="सरसों", season="Rabi (रबी)", emoji="🌼",
        sow_window="mid-Oct – Nov", duration=135,
        note="Launch crop. Sulphur matters a lot for oil content, and aphids at "
             "flowering are the #1 pest — scout weekly from flowering.",
        stages=[
            dict(key="sowing", name="Sowing & germination", hindi="बुवाई व अंकुरण",
                 start=0, end=15, irrigate=False,
                 tasks=["हल्की, भुरभुरी मिट्टी में उथली बुवाई।",
                        "15–20 दिन पर घना पौध हटाकर दूरी (thinning) बनाएँ।"],
                 watch="प्रति पौधा जगह ज़रूरी — घनी फ़सल पैदावार घटाती है।"),
            dict(key="rosette", name="Vegetative / rosette", hindi="बढ़वार",
                 start=16, end=40, irrigate=True,
                 tasks=["पहली सिंचाई ~30 दिन पर।",
                        "मिट्टी जाँच अनुसार नाइट्रोजन व सल्फर — सल्फर तेल के लिए ज़रूरी।"],
                 watch="पत्ती पीली/छोटी = पोषक कमी; सल्फर पर KVK से सलाह।"),
            dict(key="flowering", name="Flowering", hindi="फूल आना",
                 start=41, end=70, irrigate=True,
                 tasks=["फूल अवस्था पर सिंचाई; पानी की कमी न हो।",
                        "माहू (aphid) की साप्ताहिक निगरानी — यही सबसे बड़ा नुकसान।"],
                 watch="पत्ती/फूल पर काले-हरे कीट के झुंड = माहू — तुरंत विशेषज्ञ सलाह।"),
            dict(key="podding", name="Siliqua / pod formation", hindi="फली बनना",
                 start=71, end=100, irrigate=True,
                 tasks=["फली भरते समय सिंचाई — दाना यहीं बनता है।",
                        "माहू नियंत्रण जारी; कोई कीटनाशक मात्रा KVK-अनुमोदित ही।"],
                 watch="देर से माहू फली को खोखला कर देता है।"),
            dict(key="harvest", name="Maturity & harvest", hindi="पकाई व कटाई",
                 start=101, end=135, irrigate=False, sell=True,
                 tasks=["फली पीली पड़ने पर कटाई; झड़ने से पहले काटें।",
                        "कटाई के बाद बेचने का फ़ैसला (Sell/Wait) देखें।"],
                 watch="ज़्यादा पकने पर फली चटककर दाना गिर जाता है।"),
        ]),
    "gram": dict(
        name="Gram (Chana)", hindi="चना", season="Rabi (रबी)", emoji="🫛",
        sow_window="Oct – Nov", duration=120,
        note="Mostly rainfed and hardy; over-irrigation causes wilt. Pod-borer at "
             "flowering/podding is the key pest.",
        stages=[
            dict(key="sowing", name="Sowing & germination", hindi="बुवाई व अंकुरण",
                 start=0, end=20, irrigate=False,
                 tasks=["नमी संरक्षित मिट्टी में बुवाई; बीज उपचार करें।",
                        "अधिक पानी से बचें — उकठा (wilt) का ख़तरा।"],
                 watch="जल-जमाव व उकठा रोग पर नज़र।"),
            dict(key="veg", name="Vegetative growth", hindi="बढ़वार",
                 start=21, end=55, irrigate=False,
                 tasks=["ज़रूरत पड़ने पर एक हल्की सिंचाई।",
                        "खरपतवार निराई; चना को शाखाएँ बनने दें।"],
                 watch="ज़्यादा नाइट्रोजन/पानी से बचें।"),
            dict(key="flowering", name="Flowering & podding", hindi="फूल व फली",
                 start=56, end=95, irrigate=True,
                 tasks=["फूल-फली पर एक सिंचाई (यदि सूखा)।",
                        "फली-छेदक (pod borer) की निगरानी — विशेषज्ञ सलाह पर नियंत्रण।"],
                 watch="कमला/फली-छेदक इल्ली दानों को खा जाती है।"),
            dict(key="harvest", name="Maturity & harvest", hindi="पकाई व कटाई",
                 start=96, end=120, irrigate=False, sell=True,
                 tasks=["पौधा सूखने व फली सख़्त होने पर कटाई।",
                        "बेचने का फ़ैसला देखें।"],
                 watch="ज़्यादा सूखने पर फली चटकती है।"),
        ]),
}

# Crops we forecast prices for → the sell-timing tie-in can show a live decision.
SELL_CROPS = {"wheat", "mustard"}


def list_crops() -> list[dict]:
    """Summary card for each crop in the calendar."""
    return [dict(key=k, name=c["name"], hindi=c["hindi"], emoji=c["emoji"],
                 season=c["season"], sow_window=c["sow_window"], duration=c["duration"],
                 stages=len(c["stages"]))
            for k, c in CROPS.items()]


def get_crop(crop_id: str) -> dict | None:
    c = CROPS.get((crop_id or "").lower())
    if not c:
        return None
    return {"key": (crop_id or "").lower(), **c}


def _weather_note(stage: dict, town: str) -> dict | None:
    """Adjust this stage's irrigation/spray advice to the next few days' weather.
    Returns a small dict {icon, text} or None if weather is unavailable."""
    w = weather_service.get_location(town)
    if not w:
        return None
    upcoming = w["days"][:3]
    rain3 = sum((d.get("rain") or 0) for d in upcoming)
    tmax3 = max((d.get("tmax") or 0) for d in upcoming)
    wet = rain3 >= 10 or any((d.get("rain_pct") or 0) >= 60 for d in upcoming)

    if stage.get("irrigate") and wet:
        return dict(icon="🌧️", text=f"{town} में अगले 3 दिन बारिश की संभावना "
                    f"(~{round(rain3)}mm) — नियोजित सिंचाई 2–3 दिन टाल दें।")
    if stage.get("irrigate") and tmax3 >= 38:
        return dict(icon="🥵", text=f"{town} में तेज़ गर्मी (~{round(tmax3)}°C) — इस "
                    "अवस्था में नमी बनाए रखें, सिंचाई सुबह/शाम करें।")
    if not stage.get("irrigate") and wet and stage.get("sell"):
        return dict(icon="⛈️", text=f"{town} में बारिश की संभावना — पकी/कटी फ़सल को "
                    "ढककर सुरक्षित रखें, कटाई का समय उसी अनुसार तय करें।")
    if wet:
        return dict(icon="🌦️", text=f"{town} में बारिश की संभावना — किसी भी छिड़काव को टालें।")
    return None


def _sell_note(session, crop_id: str) -> dict | None:
    """At maturity, surface OUR live Sell/Wait/Hold call for this crop (best mandi).

    The calendar's core advice is DB-independent, so a price-DB hiccup must not take
    the page down — on any DB error we just drop the (optional) sell card."""
    if crop_id not in SELL_CROPS or session is None:
        return None
    try:
        rows = [r for r in public_service.live_prices(session)
                if r["crop"].lower() == crop_id and r.get("price")]
    except SQLAlchemyError:
        return None
    if not rows:
        return None
    # Prefer a clear SELL, else the highest current price.
    rows.sort(key=lambda r: (r["decision"] != "SELL", -(r["price"] or 0)))
    best = rows[0]
    return dict(crop=best["crop"], mandi=best["mandi"], price=best["price"],
                decision=best["decision"], lo=best["lo"], hi=best["hi"],
                conf=best["conf"])


def advisory(crop_id: str, sowing: str, town: str = "Gohad", session=None) -> dict | None:
    """Full stage-aware advisory for a crop given its sowing date.

    Returns the crop, the computed current stage, progress, days-to-harvest, a
    weather-adjusted note and (at maturity) a live sell decision. `sowing` is an
    ISO date string (YYYY-MM-DD); if missing/invalid we return the plain calendar.
    """
    crop = get_crop(crop_id)
    if not crop:
        return None
    town = town if town in weather_service.LOCATIONS else "Gohad"

    das = None
    try:
        if sowing:
            das = (date.today() - date.fromisoformat(sowing)).days
    except ValueError:
        das = None

    current = nxt = None
    status = "calendar"           # no valid sowing date → show the plain timeline
    progress = days_to_harvest = None

    if das is not None:
        dur = crop["duration"]
        progress = max(0, min(100, round(100 * das / dur))) if dur else None
        days_to_harvest = dur - das
        if das < 0:
            status = "presow"      # sowing date is in the future
        elif das > crop["stages"][-1]["end"]:
            status = "mature"      # past the last stage — ready/overdue
            current = crop["stages"][-1]
        else:
            status = "growing"
            for i, s in enumerate(crop["stages"]):
                if s["start"] <= das <= s["end"]:
                    current = s
                    nxt = crop["stages"][i + 1] if i + 1 < len(crop["stages"]) else None
                    break

    weather = _weather_note(current, town) if current else None
    sell = _sell_note(session, crop["key"]) if (current and current.get("sell")) or status == "mature" else None

    return dict(crop=crop, town=town, sowing=sowing, das=das, status=status,
                current=current, next=nxt, progress=progress,
                days_to_harvest=days_to_harvest, weather=weather, sell=sell,
                towns=list(weather_service.LOCATIONS.keys()))
