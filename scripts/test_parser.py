"""Parse the saved real Booking.com markdown. Zero credits."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from providers.booking import parse_search_markdown, debug_stats
from schemas.models import Requirements

req = Requirements(city="London", check_in="2027-03-10", check_out="2027-03-15",
                   nights=5, guests=2, currency="INR", budget_total=80000)
md = (ROOT / "scripts/_booking_en.md").read_text(encoding="utf-8")
hotels = parse_search_markdown(md, req)
print("=== COVERAGE ===")
print(json.dumps(debug_stats(hotels), indent=1))
print("\n=== FIRST 5 ===")
for h in hotels[:5]:
    print(f"\n{h.name}")
    print(f"  price={h.base_price} {h.currency} | rating={h.rating}/5 ({h.review_count} reviews)")
    print(f"  room={h.room_type} | dist={h.distance_km} | bfast={h.breakfast_included} | cancel={h.free_cancellation}")
    print(f"  charges={[(c.label,c.amount,c.confidence) for c in h.charges]}")
    print(f"  missing={h.missing_financials}")
    print(f"  url={h.source_url[:95]}")
