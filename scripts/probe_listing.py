"""What does Chromium actually get from a Booking.com listing? Diagnostic only."""
import asyncio, re, sys
from playwright.async_api import async_playwright

BASE = "https://www.booking.com/hotel/gb/the-haydon-by-nestor.en-gb.html"
QS = "?checkin=2027-03-10&checkout=2027-03-15&group_adults=2&no_rooms=1&group_children=0&selected_currency=INR&lang=en-gb"

async def probe(pw, label, url, headless):
    b = await pw.chromium.launch(headless=headless, args=["--disable-blink-features=AutomationControlled"])
    ctx = await b.new_context(viewport={"width":1440,"height":900}, locale="en-GB",
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
    p = await ctx.new_page()
    try:
        r = await p.goto(url, wait_until="domcontentloaded", timeout=40000)
        status = r.status if r else None
        try: await p.wait_for_load_state("networkidle", timeout=15000)
        except Exception: pass
        text = await p.inner_text("body")
        title = await p.title()
        prices = re.findall(r"(?:Rs\.|₹|INR)\s?[\d,]{4,}", text)
        btns = await p.eval_on_selector_all("button, a[role=button], input[type=submit]",
                    "els => els.map(e => (e.innerText||e.value||'').trim()).filter(Boolean).slice(0,40)")
        shot = f".cache/shots/probe-{label}.png"; await p.screenshot(path=shot)
        print(f"\n[{label}] http={status} title={title[:60]!r} text_len={len(text)} prices={len(prices)} {prices[:4]}")
        print(f"   url_now={p.url[:110]}")
        print(f"   commit-ish buttons: {[x for x in btns if re.search(r'(?i)reserve|book|pay|confirm', x)][:8]}")
        print(f"   first 220 chars: {text[:220]!r}")
    except Exception as e:
        print(f"[{label}] ERROR {type(e).__name__}: {e}")
    finally:
        await b.close()

async def main():
    async with async_playwright() as pw:
        await probe(pw, "headless-nodates", BASE, True)
        await probe(pw, "headless-dates", BASE + QS, True)

asyncio.run(main())
