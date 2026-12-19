"""Read Booking.com's reservation-step structure. Diagnostic only.

Goes listing -> choose 1 room -> "I'll reserve" (non-binding: it only opens the guest
details form). Fills nothing, submits nothing, then closes.
"""
import asyncio
import json
import re
import sys

from playwright.async_api import async_playwright

URL = ("https://www.booking.com/hotel/gb/the-haydon-by-nestor.en-gb.html"
       "?checkin=2027-03-10&checkout=2027-03-15&group_adults=2&no_rooms=1"
       "&group_children=0&selected_currency=INR&lang=en-gb")

LIST_CONTROLS = """els => els.filter(e => e.getClientRects().length).map(e => ({
  tag: e.tagName, type: e.type || '', name: e.name || '', id: e.id || '',
  text: (e.innerText || e.value || e.getAttribute('aria-label') || '').trim().slice(0, 60),
  auto: e.autocomplete || '', cls: (e.className || '').toString().slice(0, 60)}))"""


async def load(page, url):
    await page.goto(url, wait_until="domcontentloaded")
    try:
        await page.wait_for_load_state("networkidle", timeout=20000)
    except Exception:
        pass


async def main():
    async with async_playwright() as pw:
        ctx = await pw.chromium.launch_persistent_context("", headless=False, locale="en-GB",
                                                          viewport={"width": 1440, "height": 900})
        page = ctx.pages[0]
        page.set_default_timeout(30000)
        await load(page, URL)
        if "checkin=" not in page.url:
            await load(page, URL)
        print("LISTING url has dates:", "checkin=" in page.url)

        selects = await page.locator("select").evaluate_all(
            "els => els.map(e => ({name: e.name, id: e.id, opts: [...e.options].slice(0,3).map(o => o.value)}))")
        rooms = [s for s in selects if re.match(r"nr_rooms_", s["name"] or "")]
        print("room selects:", len(rooms), json.dumps(rooms[:3]))
        buttons = await page.locator("button").evaluate_all(LIST_CONTROLS)
        print("reserve-like buttons:", [b for b in buttons if re.search(r"(?i)reserve", b["text"])][:5])

        if not rooms:
            print("NO ROOM SELECT - stopping")
            await ctx.close(); return
        await page.select_option(f'select[name="{rooms[0]["name"]}"]', index=1)
        await page.wait_for_timeout(1200)
        # The room-table form's submit button. Its label varies ("I'll reserve",
        # "Reserve"); the header "Reserve your ... stay" button only scrolls.
        btn = page.locator("button.hp_rt_input, button.js-reservation-button").first
        print("room-table submit:", await btn.inner_text(), "| visible:", await btn.is_visible())
        await btn.scroll_into_view_if_needed()
        await btn.click()
        try:
            await page.wait_for_url(re.compile(r"secure\.booking\.com|book\.html"), timeout=30000)
        except Exception as e:
            print("did not reach details page:", e)
        try:
            await page.wait_for_load_state("networkidle", timeout=15000)
        except Exception:
            pass
        print("DETAILS url:", page.url.split("?")[0])
        fields = await page.locator("input, select, textarea").evaluate_all(LIST_CONTROLS)
        print("fields:")
        for f in fields:
            if f["type"] not in ("hidden",):
                print("  ", json.dumps(f))
        btns = await page.locator("button, input[type=submit]").evaluate_all(LIST_CONTROLS)
        print("buttons:", [b["text"] for b in btns if b["text"]][:25])
        body = await page.inner_text("body")
        print("body mentions payment:", bool(re.search(r"(?i)payment|card number", body)),
              "| final details:", bool(re.search(r"(?i)final details", body)))
        await page.screenshot(path=".cache/shots/probe-details.png")
        await ctx.close()


asyncio.run(main())
