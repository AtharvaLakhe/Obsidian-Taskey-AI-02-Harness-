"""llm_extract probe against real Booking.com. 10 credits."""
import asyncio, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
for line in (ROOT / ".env").read_text().splitlines():
    if "=" in line and not line.startswith("#"):
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())

from providers.schema import HOTEL_LIST_SCHEMA
from services.olostep import OlostepClient

URL = (
    "https://www.booking.com/searchresults.html"
    "?ss=London&checkin=2027-03-10&checkout=2027-03-15"
    "&group_adults=2&no_rooms=1&group_children=0&selected_currency=INR"
)


async def main():
    client = OlostepClient(use_cache=True)
    result = await client.scrape(
        URL, formats=["markdown"], llm_extract_schema=HOTEL_LIST_SCHEMA,
        country="IN", wait_before_scraping=4000,
    )
    jc = result.get("json_content")
    if isinstance(jc, str):
        jc = json.loads(jc) if jc.strip() else {}
    hotels = (jc or {}).get("hotels", [])
    print(f"=== HOTELS EXTRACTED: {len(hotels)} ===")
    for h in hotels[:6]:
        print(json.dumps(h, ensure_ascii=False))
    print("TELEMETRY:", json.dumps(client.telemetry(), indent=1, default=str)[:700])


asyncio.run(main())
