"""Leaf-health pre-check — a real, free, offline analysis of an uploaded crop photo.

Full CNN disease classification (PlantVillage/Claude-vision) is the roadmap goal.
Until then this does something genuinely useful at zero cost: it segments the leaf
by colour (numpy) and measures how much of it is healthy green vs yellow (chlorosis)
vs brown/black (necrosis) — a real stress signal computed from the actual pixels.

It is honestly labelled a PRE-CHECK, not a diagnosis: high stress routes the farmer
to the advisory / KVK. No pretending a model named a disease it didn't.
"""

import io

import numpy as np
from PIL import Image

MAX_SIDE = 256  # downscale for speed; plenty for colour ratios


MAX_PIXELS = 40_000_000  # reject decompression bombs (~40 MP is plenty for any photo)


def _load(image_bytes: bytes) -> np.ndarray | None:
    try:
        img = Image.open(io.BytesIO(image_bytes))
        # Check dimensions BEFORE decoding pixels — stops decompression-bomb DoS.
        w, h = img.size
        if w * h > MAX_PIXELS:
            return None
        img = img.convert("RGB")
    except Exception:
        return None
    img.thumbnail((MAX_SIDE, MAX_SIDE))
    return np.asarray(img, dtype=np.int16)


def _cluster_frac(mask) -> float:
    """Fraction of masked pixels that touch another masked pixel — high = the colour
    forms defined patches (e.g. disease spots) rather than diffuse specks."""
    total = int(mask.sum())
    if total < 20:
        return 0.0
    neigh = (np.roll(mask, 1, axis=0) | np.roll(mask, -1, axis=0)
             | np.roll(mask, 1, axis=1) | np.roll(mask, -1, axis=1))
    return float((mask & neigh).sum()) / total


# Candidate causes the colour/pattern signal can point at. Each carries plain-Hindi
# wording; scoring below turns the measured symptoms into a ranked shortlist.
def _diagnose(green_pct: int, yellow_pct: int, brown_pct: int,
              pale: bool, interveinal: bool, brown_cluster: float, crop: str) -> list[dict]:
    crop = (crop or "").lower()
    is_oilseed = crop in ("mustard", "sarson", "oilseed")

    causes = [
        dict(key="healthy", name="Healthy leaf", hindi="स्वस्थ पत्ती",
             why="पत्ती ज़्यादातर हरी है", advice="सामान्य देखभाल जारी रखें; हर हफ़्ते नज़र रखें।",
             score=green_pct * (1.2 if green_pct >= 80 else 0.7)),
        dict(key="nitrogen", name="Nitrogen (N) deficiency", hindi="नाइट्रोजन (N) की कमी",
             why="पुरानी/निचली पत्तियों में एक-सा पीलापन",
             advice="मिट्टी जाँच के अनुसार यूरिया की सही मात्रा डालें — ज़रूरत से ज़्यादा नहीं।",
             score=yellow_pct * (1.15 if pale else 0.8)),
        dict(key="sulphur", name="Sulphur (S) deficiency", hindi="सल्फर (S) की कमी",
             why="नई/ऊपरी पत्तियों का पीला पड़ना (तिलहन/सरसों में आम)",
             advice="जिप्सम या सल्फर-युक्त खाद पर KVK/विशेषज्ञ से सलाह लें।",
             score=yellow_pct * (0.95 if is_oilseed else 0.35)),
        dict(key="iron_mg", name="Iron / Magnesium (interveinal)", hindi="आयरन/मैग्नीशियम की कमी",
             why="हरी नसें, उनके बीच का हिस्सा पीला",
             advice="सूक्ष्म-पोषक (micronutrient) स्प्रे केवल विशेषज्ञ सलाह पर।",
             score=yellow_pct * (1.0 if interveinal else 0.3)),
        dict(key="fungal", name="Fungal leaf spot / blight", hindi="फफूँद जनित धब्बा/झुलसा रोग",
             why="भूरे/काले धब्बे, किनारे सूखे — गुच्छों में",
             advice="प्रभावित पत्तियाँ हटाएँ; कोई फफूँदनाशी केवल विशेषज्ञ की सलाह व मात्रा पर।",
             score=brown_pct * (1.3 if brown_cluster >= 0.55 else 0.7)),
        dict(key="scorch", name="Heat / water stress", hindi="गर्मी/पानी का तनाव",
             why="किनारों से सूखापन, फैला हुआ भूरापन (धब्बे नहीं)",
             advice="सिंचाई का समय सुबह/शाम रखें; जल-जमाव और तेज़ धूप से बचाएँ।",
             score=brown_pct * (0.9 if brown_cluster < 0.55 else 0.4)),
    ]
    # Keep meaningful candidates; always keep the top one.
    ranked = sorted(causes, key=lambda c: -c["score"])
    picked = [c for c in ranked if c["score"] >= 8][:3] or ranked[:1]
    tot = sum(c["score"] for c in picked) or 1.0
    for c in picked:
        c["pct"] = round(100 * c["score"] / tot)
    return picked


def analyze(image_bytes: bytes, crop: str = "") -> dict:
    arr = _load(image_bytes)
    if arr is None:
        return {"ok": False, "error": "Couldn't read that image. Please upload a clear JPG/PNG photo."}

    r, g, b = arr[..., 0], arr[..., 1], arr[..., 2]
    bright = (r + g + b) / 3.0

    # Colour masks (heuristic, tuned for leaf photos). Order matters: brown excludes
    # both green and yellow so a bright-yellow leaf isn't double-counted as necrosis.
    green = (g > r + 8) & (g > b + 8) & (g > 50)
    yellow = (r > 120) & (g > 110) & (b < 110) & (np.abs(r - g) < 55)
    brown = (r > 55) & (r >= g) & (g >= b) & (bright < 155) & (bright > 25) & ~green & ~yellow
    leaf = green | yellow | brown

    total = arr.shape[0] * arr.shape[1]
    leaf_px = int(leaf.sum())
    leaf_frac = leaf_px / total if total else 0.0

    if leaf_frac < 0.12:
        return {"ok": True, "leaf_detected": False,
                "message": "फ़सल/पत्ती साफ़ नहीं दिखी। कृपया पत्ती के पास से, अच्छी रौशनी में फ़ोटो लें।",
                "health": None, "green": 0, "yellow": 0, "brown": 0,
                "verdict": "RETAKE", "advice": [], "route_expert": False}

    gp = int(green.sum()); yp = int(yellow.sum()); bp = int(brown.sum())
    denom = max(gp + yp + bp, 1)
    green_pct = round(100 * gp / denom)
    yellow_pct = round(100 * yp / denom)
    brown_pct = round(100 * bp / denom)
    health = green_pct  # healthy = share of leaf that is green

    # Pattern signals for the differential (all past-cheap, computed from the masks):
    #  * pale        — green tissue is weakly green (low g-r) => nitrogen-style fading
    #  * interveinal — green and yellow both substantial => veins green, tissue yellow
    #  * brown_cluster — brown forms defined patches (disease spots) vs diffuse browning
    gr_mean = float((g - r)[green].mean()) if gp > 50 else 30.0
    pale = gr_mean < 22
    interveinal = (25 <= green_pct <= 70) and (yellow_pct >= 22)
    brown_cluster = _cluster_frac(brown)
    causes = _diagnose(green_pct, yellow_pct, brown_pct, pale, interveinal, brown_cluster, crop)

    if health >= 85:
        verdict, headline = "HEALTHY", "पत्ती ज़्यादातर स्वस्थ दिख रही है ✅"
        advice = ["फ़सल अच्छी दिख रही है — सामान्य देखभाल जारी रखें।",
                  "हर हफ़्ते नज़र रखें; नई पत्तियों पर धब्बे दिखें तो दोबारा जाँचें।"]
        route = False
    elif health >= 60:
        verdict, headline = "MILD_STRESS", "हल्का तनाव — कुछ पीलापन/धब्बे दिख रहे हैं ⚠️"
        advice = ["पीली पत्तियाँ पोषक-तत्व की कमी या शुरुआती रोग का संकेत हो सकती हैं।",
                  "प्रभावित पत्तियाँ हटाएँ; ज़्यादा नमी/पानी जमाव से बचें।",
                  "3–4 दिन में सुधार न हो तो कृषि विशेषज्ञ/KVK से पूछें।"]
        route = True
    else:
        verdict, headline = "HIGH_STRESS", "ज़्यादा तनाव — काफ़ी पीलापन/सूखापन ❗"
        advice = ["पत्ती का बड़ा हिस्सा पीला/भूरा है — संभावित रोग या पोषण की कमी।",
                  "तुरंत KVK/कृषि अधिकारी को यह फ़ोटो दिखाएँ।",
                  "कोई दवा/मात्रा विशेषज्ञ की सलाह पर ही डालें (सुरक्षा)।"]
        route = True

    return {"ok": True, "leaf_detected": True, "message": headline, "verdict": verdict,
            "health": health, "green": green_pct, "yellow": yellow_pct, "brown": brown_pct,
            "advice": advice, "route_expert": route, "causes": causes,
            "note": "यह एक प्रारंभिक जाँच है (pre-check), पक्की पहचान नहीं। दवा/खाद डालने से पहले KVK/कृषि विशेषज्ञ से पुष्टि करें।"}
