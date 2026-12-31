"""Future-integration hooks — the 'keys' for features we haven't built yet.

Each PLANNED feature in catalog.py points to a key here. A hook records exactly
where and how the real integration will drop in (provider, the function signature
we'll implement, the DB table already reserved for it). Calling a hook today returns
a structured 'planned' response instead of a fake result — so the wiring exists,
the API route is real, and nothing silently pretends to work.

When a feature is built, replace `handler=_planned` with the real implementation;
the route, the catalog entry, and the website badge all update from one place.
"""

from dataclasses import dataclass, field
from typing import Callable


@dataclass
class Hook:
    key: str
    title: str
    provider: str            # the service/model we intend to integrate
    signature: str           # the function we will implement
    reserved_table: str      # schema is already provisioned for this
    handler: Callable = field(default=None)

    def call(self, **kwargs) -> dict:
        if self.handler is not None:
            return self.handler(**kwargs)
        return {
            "status": "planned",
            "feature": self.key,
            "message": f"{self.title} is designed and reserved, not yet live.",
            "integration": {
                "provider": self.provider,
                "implements": self.signature,
                "reserved_table": self.reserved_table,
            },
        }


# key -> Hook. reserved_table names already exist in the schema (see models.py).
HOOKS: dict[str, Hook] = {
    "transport_net": Hook(
        "transport_net", "Cross-mandi net-of-transport", "internal geo + diesel calc",
        "net_realisation(pair, quintals, distance_km) -> Rs_per_qtl", "mandis"),
    "whatsapp_send": Hook(
        "whatsapp_send", "WhatsApp advisory delivery", "Meta WhatsApp Cloud API",
        "send_template(phone, advisory) -> message_id", "message_log"),
    "voice_tts": Hook(
        "voice_tts", "Voice advisory (TTS)", "Bhashini TTS (Sarvam fallback)",
        "synthesize(text, lang) -> audio_url", "message_log"),
    "weather": Hook(
        "weather", "Weather-aware advisory", "Open-Meteo",
        "fetch_forecast(lat, lon) -> daily[]", "weather_history"),
    "disease_detect": Hook(
        "disease_detect", "Crop disease detection", "MobileNet/EfficientNet + Claude-vision",
        "diagnose(image) -> {disease, severity, remedy, confidence}", "crop_health_reports"),
    "yield_predict": Hook(
        "yield_predict", "Yield prediction", "APY-calibrated XGBoost (+ Sentinel-2 NDVI v2.1)",
        "estimate(crop, area, sowing_date) -> {low, high, expected_income}", "yield_estimates"),
    "soil_plan": Hook(
        "soil_plan", "Soil report → fertiliser plan", "Tesseract OCR + ICAR/SHC rules",
        "plan(soil_card | manual) -> schedule[]  (pesticide doses KVK-gated)", "soil_reports"),
    "crop_calendar": Hook(
        "crop_calendar", "Personalised crop calendar", "rules over crop + sowing + region",
        "calendar(crop, sowing_date) -> stages[]", "crop_health_reports"),
    "agri_doctor": Hook(
        "agri_doctor", "Ask an agri-doctor", "KVK / agronomist routing",
        "escalate(farmer, query) -> ticket", "user_events"),
    "input_marketplace": Hook(
        "input_marketplace", "Agri-input marketplace", "Phase-2 catalog + partners",
        "list_inputs(crop, stage) -> products[]", "marketplace_orders"),
    "market_linkage": Hook(
        "market_linkage", "Buyer–seller linkage", "Partner Portal (mandi/factory/warehouse)",
        "match(produce, geo) -> buyers[]", "factory_demand"),
    "credit_insurance": Hook(
        "credit_insurance", "Credit & insurance", "NBFC / insurer partners (P3)",
        "offer(farmer_profile) -> products[]", "audit_logs"),
    "satellite": Hook(
        "satellite", "Satellite crop intelligence", "Sentinel-2 NDVI via Google Earth Engine",
        "ndvi(field_polygon, date_range) -> {ndvi, crop_health, stress_zones}", "yield_estimates"),
}


def call_hook(key: str, **kwargs) -> dict | None:
    hook = HOOKS.get(key)
    return hook.call(**kwargs) if hook else None
