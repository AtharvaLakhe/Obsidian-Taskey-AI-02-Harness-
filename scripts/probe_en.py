import asyncio, os, re, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1); os.environ.setdefault(k.strip(), v.strip())
from services.olostep import OlostepClient

URL = ("https://www.booking.com/searchresults.en-gb.html?ss=London"
       "&checkin=2027-03-10&checkout=2027-03-15&group_adults=2&no_rooms=1"
       "&group_children=0&selected_currency=INR&lang=en-gb")

async def main():
    c = OlostepClient(use_cache=True)
    r = await c.scrape(URL, formats=["markdown"], country="GB")
    md = r.get("markdown_content") or ""
    Path("scripts/_booking_en.md").write_text(md, encoding="utf-8")
    print("chars:", len(md), "| credits:", c.telemetry()["credits_used"])
    i = [m.start() for m in re.finditer(r"₹\s?[\d,]{5,}", md)]
    print("prices:", len(i))
    if i: print("\n===== SAMPLE =====\n", md[max(0,i[0]-1200):i[0]+400])
asyncio.run(main())
