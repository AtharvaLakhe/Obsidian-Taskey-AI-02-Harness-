"""Can Olostep fetch provider search pages as markdown? 1 credit each."""
import asyncio, json, os, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

from services.olostep import OlostepClient

CI, CO = "2027-03-10", "2027-03-15"
TARGETS = {
    "booking": f"https://www.booking.com/searchresults.html?ss=London&checkin={CI}&checkout={CO}&group_adults=2&no_rooms=1&group_children=0&selected_currency=INR",
    "agoda": f"https://www.agoda.com/search?city=14690&checkIn={CI}&checkOut={CO}&adults=2&rooms=1&currency=INR",
    "hotels_com": f"https://www.hotels.com/Hotel-Search?destination=London&startDate={CI}&endDate={CO}&adults=2&rooms=1",
}
PRICE = re.compile(r"(?:INR|₹|£|\$|GBP)\s?[\d,]{3,}")


async def probe(client, name, url):
    try:
        r = await client.scrape(url, formats=["markdown"], country="IN")
    except Exception as exc:
        print(f"{name:12} FAIL  {str(exc)[:130]}")
        return
    md = r.get("markdown_content") or ""
    links = r.get("links_on_page") or []
    hotel_links = [l for l in links if isinstance(l, str) and ("/hotel/" in l or "/hotels/" in l)]
    prices = PRICE.findall(md)
    title = (r.get("page_metadata") or {}).get("title", "")
    print(f"{name:12} OK  md={len(md):>7}c  prices={len(prices):>3}  hotel_links={len(hotel_links):>3}  title={title[:50]!r}")
    if prices:
        print(f"{'':12} sample prices: {prices[:6]}")
    Path(f"scripts/_{name}.md").write_text(md, encoding="utf-8")


async def main():
    client = OlostepClient(use_cache=True)
    await asyncio.gather(*(probe(client, n, u) for n, u in TARGETS.items()))
    t = client.telemetry()
    print(f"\ncredits_used={t['credits_used']} remaining={t['credits_remaining']} ok={t['ok_calls']} failed={t['failed_calls']} cached={t['cache_hits']}")


asyncio.run(main())
