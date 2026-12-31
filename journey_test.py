"""End-to-end farmer-journey click-through with screenshots (Playwright)."""
import sys
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8000"
SHOTS = "screenshots"
TEST_PHONE = "9876500001"
results = []


def log(step, ok, extra=""):
    results.append((step, ok, extra))
    print(f"  [{'OK' if ok else 'FAIL'}] {step} {extra}")


with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1280, "height": 900})

    # 1. Home
    page.goto(BASE, wait_until="networkidle")
    page.evaluate("document.querySelectorAll('.reveal').forEach(e=>e.classList.add('in'))")
    page.screenshot(path=f"{SHOTS}/01_home.png", full_page=True)
    log("Home loads", "AI Operating" in page.content())

    # 2. Register -> dashboard
    page.goto(f"{BASE}/register", wait_until="networkidle")
    page.fill("input[name=phone]", TEST_PHONE)
    page.fill("input[name=name]", "Ramesh Journey")
    page.fill("input[name=village]", "Gohad")
    page.screenshot(path=f"{SHOTS}/02_register.png", full_page=True)
    page.click("button[type=submit]")
    page.wait_for_load_state("networkidle")
    on_dash = "/dashboard" in page.url
    page.screenshot(path=f"{SHOTS}/03_dashboard.png", full_page=True)
    log("Register -> dashboard", on_dash and "Ramesh Journey" in page.content(), f"url={page.url}")

    # 3. Live Prices
    page.goto(f"{BASE}/prices", wait_until="networkidle")
    page.screenshot(path=f"{SHOTS}/04_prices.png", full_page=True)
    log("Live Prices", "SELL" in page.content() or "HOLD" in page.content() or "WAIT" in page.content())

    # 4. Weather (real Open-Meteo)
    page.goto(f"{BASE}/weather", wait_until="networkidle")
    page.screenshot(path=f"{SHOTS}/05_weather.png", full_page=True)
    log("Weather", "Gohad" in page.content() and "°C" in page.content())

    # 5. Ask AI (type + get answer)
    page.goto(f"{BASE}/assistant", wait_until="networkidle")
    page.fill("#q", "Gohad me wheat bechu ya ruku?")
    page.click("#f button[type=submit]")
    page.wait_for_timeout(2500)
    page.screenshot(path=f"{SHOTS}/06_ask_ai.png", full_page=True)
    msgs = page.query_selector_all(".msg.bot")
    log("Ask AI answers", len(msgs) >= 2, f"bot msgs={len(msgs)}")

    # 6. Insights
    page.goto(f"{BASE}/insights", wait_until="networkidle")
    page.screenshot(path=f"{SHOTS}/07_insights.png", full_page=True)
    log("Insights", "Income for" in page.content())

    # 7. Schemes (fill + check)
    page.goto(f"{BASE}/schemes?land=2&crop=wheat", wait_until="networkidle")
    page.screenshot(path=f"{SHOTS}/08_schemes.png", full_page=True)
    log("Schemes eligibility", "PM-KISAN" in page.content())

    # 8. Finance
    page.goto(f"{BASE}/finance", wait_until="networkidle")
    page.wait_for_timeout(1500)
    page.screenshot(path=f"{SHOTS}/09_finance.png", full_page=True)
    log("Finance", "EMI" in page.content())

    # 9. My Farm (add a field)
    page.goto(f"{BASE}/farm", wait_until="networkidle")
    page.fill("input[name=name]", "North plot")
    page.fill("input[name=crop]", "Wheat")
    page.fill("input[name=area]", "2.5")
    page.click("form[action='/farm/field'] button")
    page.wait_for_load_state("networkidle")
    page.screenshot(path=f"{SHOTS}/10_farm.png", full_page=True)
    log("Farm add field", "North plot" in page.content())

    # 10. Marketplace
    page.goto(f"{BASE}/marketplace", wait_until="networkidle")
    page.screenshot(path=f"{SHOTS}/11_marketplace.png", full_page=True)
    log("Marketplace", "Urea" in page.content())

    # 11. Community
    page.goto(f"{BASE}/community", wait_until="networkidle")
    page.screenshot(path=f"{SHOTS}/12_community.png", full_page=True)
    log("Community", "Knowledge library" in page.content())

    # 12. Research
    page.goto(f"{BASE}/research", wait_until="networkidle")
    page.screenshot(path=f"{SHOTS}/13_research.png", full_page=True)
    log("Research portal", "polyline" in page.content() or "MAPE" in page.content())

    # 13. Dark mode toggle (Phase-4 polish)
    page.goto(BASE, wait_until="networkidle")
    page.click("#themeBtn")
    page.wait_for_timeout(400)
    dark = page.get_attribute("html", "data-theme") == "dark"
    page.screenshot(path=f"{SHOTS}/14_home_dark.png", full_page=True)
    log("Dark mode", dark)

    browser.close()

ok = sum(1 for _, o, _ in results if o)
print(f"\nJOURNEY: {ok}/{len(results)} steps passed")
sys.exit(0 if ok == len(results) else 1)
