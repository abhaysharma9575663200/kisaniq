"""Government schemes catalog + a simple eligibility checker (free, static rules).

Real central schemes relevant to a small MP farmer. Eligibility uses plain rules over
land size, category and whether they grow a notified crop — enough to give a genuinely
useful shortlist. Always links to the official portal; we never submit anything.
"""

SCHEMES = [
    dict(id="pmkisan", name="PM-KISAN", hindi="पीएम-किसान सम्मान निधि",
         benefit="₹6,000/year in 3 instalments, directly to your bank.",
         who="Any landholding farmer family (with cultivable land).",
         docs=["Aadhaar", "Bank account", "Land records (khasra/khatauni)"],
         link="https://pmkisan.gov.in",
         summary="A central income-support scheme that pays every eligible landholding "
                 "farmer family ₹6,000 a year — ₹2,000 every four months — straight into "
                 "their bank account.",
         how_it_helps="Cash right when the season needs it: buy seed, fertiliser or diesel "
                      "without a moneylender. Over a year it can cover a good part of one "
                      "acre's input cost — money you keep instead of borrowing.",
         steps=["Register at pmkisan.gov.in (or your CSC / village patwari) with Aadhaar.",
                "Link your bank account and complete e-KYC (mobile OTP).",
                "Get your land record verified by the local revenue officer.",
                "Track instalments in the 'Beneficiary Status' section."],
         rule=lambda f: f["land"] > 0),
    dict(id="pmfby", name="PMFBY (Fasal Bima)", hindi="प्रधानमंत्री फ़सल बीमा योजना",
         benefit="Crop insurance at ~1.5–2% premium; covers drought, flood, pest loss.",
         who="Farmers growing a notified crop (loanee & non-loanee).",
         docs=["Aadhaar", "Bank account", "Sowing certificate/land record"],
         link="https://pmfby.gov.in",
         summary="Government-backed crop insurance. You pay a tiny premium (1.5–2% for "
                 "rabi/kharif) and the scheme covers the rest; if the crop fails you get a "
                 "payout based on the loss.",
         how_it_helps="One hailstorm or dry spell can wipe out a season. For a few hundred "
                      "rupees an acre, this protects the money you've already put in — so a "
                      "bad year doesn't push you into debt.",
         steps=["Enrol before the cut-off date for your crop (through your bank or CSC).",
                "Give the sowing details and notified crop for your area.",
                "Premium is deducted / paid; keep the policy receipt.",
                "Report any crop loss within 72 hours on the PMFBY app or toll-free line."],
         rule=lambda f: f["crop"] != "none"),
    dict(id="kcc", name="Kisan Credit Card (KCC)", hindi="किसान क्रेडिट कार्ड",
         benefit="Crop loan up to your need at ~4% (with subvention). Flexible repayment.",
         who="Any cultivator — owner, tenant or sharecropper.",
         docs=["Aadhaar", "Land/tenancy proof", "Bank KYC"],
         link="https://www.myscheme.gov.in/schemes/kcc",
         summary="A simple crop-loan card from any bank. Borrow what your crop needs and pay "
                 "just ~4% interest a year (after the government subvention), repaying after "
                 "harvest.",
         how_it_helps="Replaces the 24–60% moneylender with 4% bank credit. You draw money "
                      "only when you need it and pay interest only on what you use — the "
                      "cheapest working capital a small farmer can get.",
         steps=["Apply at your bank branch (or online) with land/tenancy proof and KYC.",
                "Bank sets a credit limit from your crop and acreage.",
                "Use the card/account for inputs through the season.",
                "Repay after harvest to keep the low subvented rate."],
         rule=lambda f: True),
    dict(id="shc", name="Soil Health Card", hindi="मृदा स्वास्थ्य कार्ड",
         benefit="Free soil testing + a fertiliser plan tailored to your field.",
         who="All farmers — free of cost.",
         docs=["Aadhaar", "Field/khasra details"],
         link="https://soilhealth.dac.gov.in",
         summary="Free government soil testing. You give a soil sample and get a card showing "
                 "your field's nutrient levels (N, P, K, pH…) with an exact fertiliser plan.",
         how_it_helps="Stop guessing fertiliser. The card tells you what your soil actually "
                      "lacks, so you buy less urea/DAP and get better yield — often saving "
                      "₹1,000–2,000 an acre while improving the soil.",
         steps=["Ask your KVK / agriculture office for a soil sampling kit or visit.",
                "Submit the sample with your field (khasra) details.",
                "Collect the Soil Health Card (also on soilhealth.dac.gov.in).",
                "Follow the crop-wise fertiliser dose printed on it."],
         rule=lambda f: True),
    dict(id="kusum", name="PM-KUSUM (Solar Pump)", hindi="पीएम-कुसुम सौर पंप",
         benefit="Up to ~60% subsidy on solar irrigation pumps; cut diesel cost.",
         who="Farmers/FPOs needing irrigation, esp. with own land.",
         docs=["Aadhaar", "Land records", "Bank account"],
         link="https://pmkusum.mnre.gov.in",
         summary="Subsidy (around 60%, central + state) to install a solar irrigation pump, "
                 "so you run your pump on free sunlight instead of diesel or paid grid power.",
         how_it_helps="Diesel for irrigation is a big yearly cost. A solar pump cuts that to "
                      "near zero for years, and in some states you can even sell surplus power "
                      "back — turning your borewell into a saving, not a bill.",
         steps=["Apply on your state's PM-KUSUM portal (link opens the national page).",
                "Choose pump capacity to match your land and water need.",
                "Pay your ~40% share; subsidy covers the rest.",
                "Empanelled vendor installs and commissions the pump."],
         rule=lambda f: f["land"] >= 1),
    dict(id="enam", name="eNAM", hindi="ई-नाम (राष्ट्रीय कृषि बाज़ार)",
         benefit="Sell produce online across mandis; better price discovery.",
         who="Any farmer with produce to sell.",
         docs=["Aadhaar", "Bank account", "Mandi/registration"],
         link="https://enam.gov.in",
         summary="A national online mandi. Buyers from many markets bid for your produce on "
                 "one platform, so you're not stuck with the price of your nearest mandi alone.",
         how_it_helps="More buyers means real competition for your crop — the same idea "
                      "KisanIQ's sell/wait advice is built on. Better price discovery can add "
                      "a few percent to what you get, paid straight to your account.",
         steps=["Register on enam.gov.in (or at an eNAM-linked mandi) with Aadhaar + bank.",
                "Bring produce to the mandi; it's lot-tagged and quality-assayed.",
                "Buyers across markets bid online for your lot.",
                "Accept the best bid; payment comes to your bank."],
         rule=lambda f: f["crop"] != "none"),
    dict(id="smam", name="Farm Mechanization (SMAM)", hindi="कृषि यंत्रीकरण उप-मिशन",
         benefit="40–50% subsidy on tractors, implements, harvesters.",
         who="Individual farmers & FPOs; higher subsidy for small/marginal & SC/ST.",
         docs=["Aadhaar", "Land records", "Bank account", "Caste cert (if applicable)"],
         link="https://agrimachinery.nic.in",
         summary="Subsidy of 40–50% on farm machinery — tractors, seed drills, threshers, "
                 "harvesters — with an even higher share for small/marginal and SC/ST farmers.",
         how_it_helps="The right implement cuts labour cost and sowing/harvest time, and lets "
                      "you rent it out to neighbours for extra income. The subsidy makes "
                      "machines you couldn't afford at full price within reach.",
         steps=["Register on the state DBT / agrimachinery.nic.in portal.",
                "Pick the machine from the approved list and an empanelled dealer.",
                "Buy it; upload the invoice for subsidy verification.",
                "Subsidy is credited to your bank account (DBT)."],
         rule=lambda f: f["land"] > 0),
]


def get_scheme(scheme_id: str) -> dict | None:
    """Full detail for one scheme by id (for the overview page)."""
    for s in SCHEMES:
        if s["id"] == scheme_id:
            return {k: v for k, v in s.items() if k != "rule"}
    return None


def is_eligible(scheme_id: str, land_acres: float, crop: str) -> bool | None:
    """Whether the given inputs likely qualify for this scheme (None if unknown id)."""
    f = {"land": max(land_acres or 0.0, 0.0), "crop": crop or "none"}
    for s in SCHEMES:
        if s["id"] == scheme_id:
            return bool(s["rule"](f))
    return None


def category(land_acres: float) -> str:
    if land_acres <= 2.5:
        return "Marginal farmer (≤1 ha) — highest subsidy slabs"
    if land_acres <= 5:
        return "Small farmer (1–2 ha) — priority in most schemes"
    return "Semi-medium / medium farmer"


def check_eligibility(land_acres: float, crop: str) -> dict:
    f = {"land": max(land_acres, 0.0), "crop": crop or "none"}
    eligible, others = [], []
    for s in SCHEMES:
        item = {k: s[k] for k in ("id", "name", "hindi", "benefit", "who", "docs", "link")}
        (eligible if s["rule"](f) else others).append(item)
    return {"eligible": eligible, "others": others, "category": category(f["land"])}
