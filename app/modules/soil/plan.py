"""Soil report → fertiliser plan — a deterministic ICAR/Soil-Health-Card rules engine.

Hard safety rule (locked): every number here comes from published ICAR package-of-
practice / Soil-Health-Card norms and simple stoichiometry — NEVER from a language
model. Claude may only reword the output. Pesticide dosage is never issued here; any
plant-protection need is routed to KVK / the disease tool. All advice is labelled
advisory-not-diagnosis.

Inputs are the ratings a farmer can read straight off their Soil Health Card
(Low / Medium / High for N, P, K, organic carbon; a pH band). SHC-photo OCR is a
reserved future hook (needs Tesseract); the manual path is the robust primary.

Method:
  1. Start from the crop's recommended N-P2O5-K2O dose (kg/ha).
  2. Adjust each nutrient by the soil rating — apply MORE where the soil tests Low,
     LESS where it tests High (Low x1.25, Medium x1.0, High x0.75).
  3. Convert kg/ha -> kg/acre (x0.4047) x the farmer's acres.
  4. Turn nutrient need into actual fertiliser bags via fixed nutrient contents
     (Urea 46% N, DAP 18% N + 46% P2O5, MOP 60% K2O, Gypsum 18.6% S).
  5. Add a split-application schedule, an organic/bio suggestion and pH advice.
"""

# Recommended dose kg/ha (N, P2O5, K2O) + sulphur need + legume flag. Standard ICAR
# package-of-practice figures for the launch region's crops.
CROP_DOSES = {
    "wheat":   dict(name="Wheat",   hindi="गेहूँ",  n=120, p=60, k=40, s=0,  legume=False),
    "mustard": dict(name="Mustard", hindi="सरसों",  n=80,  p=40, k=40, s=40, legume=False),
    "gram":    dict(name="Gram",    hindi="चना",    n=20,  p=50, k=20, s=20, legume=True),
    "soybean": dict(name="Soybean", hindi="सोयाबीन", n=20,  p=60, k=40, s=20, legume=True),
    "onion":   dict(name="Onion",   hindi="प्याज़",  n=100, p=50, k=80, s=20, legume=False),
    "paddy":   dict(name="Paddy",   hindi="धान",    n=100, p=50, k=50, s=0,  legume=False),
}

RATING_FACTOR = {"low": 1.25, "medium": 1.0, "high": 0.75}
HA_PER_ACRE = 0.4047

# Nutrient content of common fertilisers (fraction).
UREA_N, DAP_N, DAP_P, MOP_K, GYPSUM_S = 0.46, 0.18, 0.46, 0.60, 0.186

PH_ADVICE = {
    "acidic":  ("अम्लीय (pH < 6.5)", "चूना (agricultural lime) की ज़रूरत हो सकती है — "
                "सही मात्रा मिट्टी जाँच के लिमिंग-रिक्वायरमेंट अनुसार KVK से पूछें।"),
    "neutral": ("उदासीन (pH 6.5–7.5)", "pH फ़सल के लिए अच्छा है — कोई सुधार ज़रूरी नहीं।"),
    "alkaline": ("क्षारीय (pH > 7.5)", "जिप्सम डालें, SSP/अमोनियम सल्फेट जैसी उर्वरक चुनें, "
                 "और जल-जमाव से बचें।"),
}


def _round5(x: float) -> int:
    """Round a per-acre fertiliser quantity to the nearest 5 kg (farmers buy in bags)."""
    return int(round(x / 5.0) * 5)


def crops() -> list[dict]:
    return [dict(key=k, name=v["name"], hindi=v["hindi"]) for k, v in CROP_DOSES.items()]


def plan(crop: str, acres: float, n: str = "medium", p: str = "medium",
         k: str = "medium", ph: str = "neutral", oc: str = "medium",
         s: str = "medium") -> dict | None:
    c = CROP_DOSES.get((crop or "").lower())
    if not c:
        return None
    acres = max(float(acres or 0), 0.0)
    if acres <= 0:
        acres = 1.0
    n, p, k = (r if r in RATING_FACTOR else "medium" for r in (n, p, k))
    ph = ph if ph in PH_ADVICE else "neutral"

    # 1-2) rating-adjusted nutrient need (kg/ha)
    n_ha = c["n"] * RATING_FACTOR[n]
    p_ha = c["p"] * RATING_FACTOR[p]
    k_ha = c["k"] * RATING_FACTOR[k]
    # 3) -> total kg for the whole plot
    per = HA_PER_ACRE * acres
    n_need, p_need, k_need = n_ha * per, p_ha * per, k_ha * per

    # 4) fertiliser products. DAP supplies the P (and some N); urea covers the rest of N.
    dap = p_need / DAP_P if p_need > 0 else 0.0
    n_from_dap = dap * DAP_N
    urea = max(0.0, (n_need - n_from_dap)) / UREA_N
    mop = k_need / MOP_K if k_need > 0 else 0.0
    # Sulphur (oilseeds/onion/pulses): gypsum, only if the crop needs S and soil isn't High.
    gypsum = 0.0
    if c["s"] > 0 and s != "high":
        s_need = c["s"] * (1.25 if s == "low" else 1.0) * per
        gypsum = s_need / GYPSUM_S

    ferts = []
    if urea > 0:   ferts.append(dict(name="Urea",   hindi="यूरिया",  kg=_round5(urea),
                                     supplies="Nitrogen (N)"))
    if dap > 0:    ferts.append(dict(name="DAP",    hindi="डीएपी",   kg=_round5(dap),
                                     supplies="Phosphorus (P) + some N"))
    if mop > 0:    ferts.append(dict(name="MOP",    hindi="एमओपी",   kg=_round5(mop),
                                     supplies="Potash (K)"))
    if gypsum > 0: ferts.append(dict(name="Gypsum", hindi="जिप्सम",  kg=_round5(gypsum),
                                     supplies="Sulphur (S)"))

    # 5) split-application schedule (basal + top-dressings). Legumes: N is small, all basal.
    urea_kg = next((f["kg"] for f in ferts if f["name"] == "Urea"), 0)
    if c["legume"]:
        schedule = [
            dict(when="बुवाई के समय (basal)",
                 what="पूरा DAP + पूरा MOP + पूरा यूरिया एक साथ; बीज को Rhizobium कल्चर से उपचारित करें।"),
            dict(when="—", what="दलहन को कम नाइट्रोजन चाहिए — ऊपरी टॉप-ड्रेसिंग की ज़रूरत नहीं।"),
        ]
    else:
        third = _round5(urea_kg / 3.0)
        schedule = [
            dict(when="बुवाई के समय (basal)",
                 what=f"पूरा DAP + पूरा MOP{' + पूरा जिप्सम' if gypsum > 0 else ''} + लगभग {third} kg यूरिया।"),
            dict(when="पहली सिंचाई / ~25–30 दिन",
                 what=f"लगभग {third} kg यूरिया टॉप-ड्रेसिंग।"),
            dict(when="~45–60 दिन (कल्ले/बढ़वार)",
                 what=f"बचा हुआ ~{max(0, urea_kg - 2*third)} kg यूरिया।"),
        ]

    organic = []
    if oc == "low":
        organic.append("मिट्टी में जैविक कार्बन कम है — 4–5 टन/एकड़ अच्छी सड़ी गोबर खाद/कम्पोस्ट डालें।")
    if c["legume"]:
        organic.append("बीज को Rhizobium + PSB कल्चर से उपचारित करें (मुफ़्त नाइट्रोजन स्थिरीकरण)।")
    else:
        organic.append("Azotobacter/PSB जैव-उर्वरक से यूरिया/DAP की ज़रूरत कुछ घटाई जा सकती है।")

    ph_label, ph_note = PH_ADVICE[ph]

    return dict(
        crop=c["name"], crop_hindi=c["hindi"], acres=acres,
        ratings=dict(n=n, p=p, k=k, ph=ph, oc=oc, s=s),
        nutrient_need=dict(n=round(n_need), p=round(p_need), k=round(k_need)),
        fertilisers=ferts, schedule=schedule, organic=organic,
        ph_label=ph_label, ph_note=ph_note, needs_sulphur=c["s"] > 0,
        note="ICAR / मृदा स्वास्थ्य कार्ड मानकों पर आधारित सामान्य सिफ़ारिश (advisory)। "
             "मात्रा आपकी मिट्टी जाँच रिपोर्ट व स्थानीय KVK सलाह के अनुसार समायोजित करें। "
             "किसी भी कीटनाशक की मात्रा यहाँ नहीं दी जाती — रोग/कीट के लिए KVK या रोग-जाँच टूल का उपयोग करें।")
