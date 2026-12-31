"""Weather Intelligence — real 7-day forecasts via Open-Meteo (free, no API key).

Open-Meteo is free for non-commercial use and needs no key, so this is a genuine
live feature at zero cost. We cache each location for 30 minutes to stay polite and
fast. Forecasts are shown for our launch mandi towns; a farm-stress hint is derived
(heat / heavy-rain / dry) so the weather ties back into the sell/grow decision.
"""

import time

import requests

# Launch-region mandi towns (lat, lon). Kept fixed = no geocoding call needed.
LOCATIONS = {
    "Gohad":   (26.43, 78.44, "Bhind"),
    "Lahar":   (26.19, 78.94, "Bhind"),
    "Gwalior": (26.22, 78.18, "Gwalior"),
    "Bhind":   (26.56, 78.79, "Bhind"),
}

BASE = "https://api.open-meteo.com/v1/forecast"
GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
CACHE_TTL_S = 30 * 60
_cache: dict[str, tuple[float, dict]] = {}
_geo_cache: dict[str, tuple[float, tuple | None]] = {}

# WMO weather codes -> (emoji, short text)
WMO = {
    0: ("☀️", "Clear"), 1: ("🌤️", "Mostly clear"), 2: ("⛅", "Partly cloudy"),
    3: ("☁️", "Overcast"), 45: ("🌫️", "Fog"), 48: ("🌫️", "Rime fog"),
    51: ("🌦️", "Light drizzle"), 53: ("🌦️", "Drizzle"), 55: ("🌧️", "Heavy drizzle"),
    61: ("🌦️", "Light rain"), 63: ("🌧️", "Rain"), 65: ("🌧️", "Heavy rain"),
    71: ("🌨️", "Light snow"), 73: ("🌨️", "Snow"), 75: ("❄️", "Heavy snow"),
    80: ("🌦️", "Rain showers"), 81: ("🌧️", "Showers"), 82: ("⛈️", "Violent showers"),
    95: ("⛈️", "Thunderstorm"), 96: ("⛈️", "Storm + hail"), 99: ("⛈️", "Severe storm"),
}
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


def _describe(code) -> tuple[str, str]:
    return WMO.get(int(code), ("🌡️", "—"))


def _fetch(lat: float, lon: float) -> dict | None:
    try:
        r = requests.get(BASE, params={
            "latitude": lat, "longitude": lon,
            "current": "temperature_2m,relative_humidity_2m,weathercode,windspeed_10m",
            "daily": ("temperature_2m_max,temperature_2m_min,precipitation_sum,"
                      "precipitation_probability_max,weathercode,windspeed_10m_max"),
            "timezone": "Asia/Kolkata", "forecast_days": 7,
        }, timeout=15)
        r.raise_for_status()
        return r.json()
    except (requests.RequestException, ValueError):
        return None


def _farm_hint(cur_temp, days) -> str:
    """One plain-language agronomy hint from the forecast."""
    rain3 = sum((days[i]["rain"] or 0) for i in range(min(3, len(days))))
    hot = any((d["tmax"] or 0) >= 42 for d in days[:3])
    if rain3 >= 25:
        return "भारी बारिश संभव — कटी फ़सल ढककर रखें, छिड़काव टालें।"
    if hot:
        return "तेज़ गर्मी — सिंचाई का समय सुबह/शाम रखें, फ़सल को पानी दें।"
    if rain3 < 1 and (cur_temp or 0) >= 35:
        return "सूखा व गर्म — नमी बनाए रखें, हल्की सिंचाई करें।"
    return "मौसम सामान्य — सामान्य खेती जारी रखें।"


def _build(name: str, district: str, raw: dict) -> dict:
    """Shape an Open-Meteo response into our current + 7-day view dict."""
    cur = raw.get("current", {})
    d = raw.get("daily", {})
    cemoji, ctext = _describe(cur.get("weathercode", 0))
    days = []
    import datetime as _dt
    for i, iso in enumerate(d.get("time", [])):
        emoji, text = _describe(d["weathercode"][i])
        dow = DOW[_dt.date.fromisoformat(iso).weekday()]
        days.append(dict(
            date=iso, dow=("आज" if i == 0 else dow), emoji=emoji, text=text,
            tmax=d["temperature_2m_max"][i], tmin=d["temperature_2m_min"][i],
            rain=d["precipitation_sum"][i], rain_pct=d["precipitation_probability_max"][i],
            wind=d["windspeed_10m_max"][i]))
    return dict(
        name=name, district=district,
        current=dict(temp=cur.get("temperature_2m"), humidity=cur.get("relative_humidity_2m"),
                     wind=cur.get("windspeed_10m"), emoji=cemoji, text=ctext),
        days=days, hint=_farm_hint(cur.get("temperature_2m"), days))


def get_location(name: str) -> dict | None:
    if name not in LOCATIONS:
        return None
    now = time.time()
    if name in _cache and now - _cache[name][0] < CACHE_TTL_S:
        return _cache[name][1]

    lat, lon, district = LOCATIONS[name]
    raw = _fetch(lat, lon)
    if raw is None:
        return _cache[name][1] if name in _cache else None
    out = _build(name, district, raw)
    _cache[name] = (now, out)
    return out


def geocode(place: str) -> tuple | None:
    """Resolve a free-text India place to (name, admin/district, lat, lon). Cached."""
    key = (place or "").strip().lower()
    if not key:
        return None
    now = time.time()
    if key in _geo_cache and now - _geo_cache[key][0] < 24 * 3600:
        return _geo_cache[key][1]
    try:
        r = requests.get(GEOCODE, params={"name": place, "count": 1, "country": "IN",
                                          "language": "en", "format": "json"}, timeout=15)
        r.raise_for_status()
        results = r.json().get("results") or []
        hit = None
        if results:
            g = results[0]
            hit = (g.get("name"), g.get("admin2") or g.get("admin1") or "India",
                   g.get("latitude"), g.get("longitude"))
    except (requests.RequestException, ValueError):
        return _geo_cache[key][1] if key in _geo_cache else None
    _geo_cache[key] = (now, hit)
    return hit


def search(place: str) -> dict | None:
    """Forecast for any searched place name (geocode -> fetch). Cached by name."""
    # Known launch towns skip geocoding and reuse the fixed-coord path.
    for town in LOCATIONS:
        if town.lower() == (place or "").strip().lower():
            return get_location(town)
    hit = geocode(place)
    if not hit:
        return None
    name, district, lat, lon = hit
    now = time.time()
    ckey = f"search:{name}:{district}"
    if ckey in _cache and now - _cache[ckey][0] < CACHE_TTL_S:
        return _cache[ckey][1]
    raw = _fetch(lat, lon)
    if raw is None:
        return _cache[ckey][1] if ckey in _cache else None
    out = _build(name, district, raw)
    _cache[ckey] = (now, out)
    return out


def all_locations() -> list[dict]:
    return [w for w in (get_location(n) for n in LOCATIONS) if w]
