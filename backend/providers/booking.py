"""Booking.com adapter.

Olostep fetches the search page as markdown (1 credit); this module parses it
deterministically. Parsing in code rather than via llm_extract is deliberate:
- it is free, so the 500-credit budget buys ~500 page fetches, not 50 extractions
- it is exact, so prices and fees are never a model's paraphrase of a number
- server-side llm_extract times out (504) on these 120KB pages

Anything the page does not state is left as None and recorded in
`missing_financials`. Nothing here infers or fills in a number.
"""
from __future__ import annotations

import hashlib
import re
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from bs4 import BeautifulSoup

from schemas.models import Charge, DataMode, Hotel, Requirements

PROVIDER = "Booking.com"
SEARCH_BASE = "https://www.booking.com/searchresults.en-gb.html"

# Each listing block starts with the property's thumbnail; the alt text is the
# canonical property name and is far more reliable than the URL slug.
_BLOCK_SPLIT = re.compile(r"\[!\[(?P<alt>[^\]]{3,160})\]\(https://cf\.bstatic\.com/")

_RE = {
    "hotel_url": re.compile(r"https://www\.booking\.com/hotel/[a-z]{2}/[a-z0-9\-]+\.[a-z\-]+\.html"),
    "image": re.compile(r"(https://cf\.bstatic\.com/xdata/images/hotel/[^\s\)]+)"),
    "scored": re.compile(r"Scored\s+(\d+(?:\.\d+)?)"),
    "reviews": re.compile(r"([\d,]+)\s+reviews?"),
    "location_score": re.compile(r"Location\s+(\d+(?:\.\d+)?)"),
    "distance_mi": re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*miles?\s*from\s*centre", re.I),
    "distance_km": re.compile(r"(?<![\d.])(\d+(?:\.\d+)?)\s*km\s*from\s*centre", re.I),
    "airport_distance": re.compile(
        r"(\d+(?:\.\d+)?)\s*(km|miles?|m)\s+(?:from|to)\s+[^()\n]{0,70}\bairport\b", re.I),
    "stars": re.compile(r"^\s*([1-5])[- ]stars?(?: hotel)?\s*$", re.M | re.I),
    "room_type": re.compile(r"^####\s+(.+?)\s*$", re.M),
    "stay": re.compile(r"(\d+)\s+nights?,\s*(\d+)\s+adults?", re.I),
    # "Original price Rs. 124,966. Current price Rs. 83,977."
    "price_pair": re.compile(r"Original price\s+(?:Rs\.?|INR|₹)\s*([\d,]+)\.\s*Current price\s+(?:Rs\.?|INR|₹)\s*([\d,]+)", re.I),
    "price_any": re.compile(r"(?:Rs\.?|INR|₹)\s*([\d,]+)"),
    "bed": re.compile(r"^\s{2,}(\d+\s+[a-z ]*bed[a-z]*)\s*$", re.I | re.M),
}

_FLAGS = {
    "taxes_included": "includes taxes and charges",
    "taxes_excluded": "additional charges may apply",
    "members_only": "sign in for this members-only price",
    "breakfast": "breakfast included",
    "free_cancellation": "free cancellation",
    "no_prepayment": "no prepayment needed",
    "near_metro": "metro access",
}


def search_url(req: Requirements) -> str:
    """Build the real Booking.com search URL from extracted requirements."""
    destination = (req.city or "") + (" Airport" if req.near_airport else "")
    parts = [
        f"ss={quote(destination)}",
        f"checkin={req.check_in}",
        f"checkout={req.check_out}",
        f"group_adults={req.guests or 2}",
        f"no_rooms={req.rooms}",
        "group_children=0",
        f"selected_currency={req.currency}",
        "lang=en-gb",
    ]
    return f"{SEARCH_BASE}?{'&'.join(parts)}"


def listing_url(source_url: str, req: Requirements) -> str:
    """The property page with the traveller's dates and party applied.

    Search results give us a bare property URL; without dates Booking.com shows no
    stay price at all, so price revalidation would have nothing to read.
    """
    base = source_url.split("?", 1)[0]
    parts = [
        f"checkin={req.check_in}",
        f"checkout={req.check_out}",
        f"group_adults={req.guests or 2}",
        f"no_rooms={req.rooms}",
        "group_children=0",
        f"selected_currency={req.currency}",
        "lang=en-gb",
    ]
    return f"{base}?{'&'.join(parts)}"


def _num(text: str | None) -> float | None:
    if not text:
        return None
    try:
        return float(text.replace(",", ""))
    except ValueError:
        return None


def _first(pattern_key: str, block: str) -> str | None:
    m = _RE[pattern_key].search(block)
    return m.group(1) if m else None


def attach_listing_details(hotels: list[Hotel], html: str) -> None:
    """Match HTML metadata by property URL. Markdown often omits star icons."""
    if not html:
        return
    by_url = {h.source_url: h for h in hotels}
    doc = BeautifulSoup(html, "html.parser")
    for card in doc.select('[data-testid="property-card"]'):
        link = card.select_one('a[href*="/hotel/"]')
        if not link:
            continue
        url = link["href"].split("?", 1)[0].split("#", 1)[0]
        hotel = by_url.get(url)
        if not hotel:
            continue
        stars = card.select_one('[data-testid="rating-stars"]')
        if stars:
            label = stars.find(attrs={"aria-label": True}) or stars
            match = re.search(r"\b([1-5])[- ]stars?\b", label.get("aria-label", ""), re.I)
            count = int(match[1]) if match else len(stars.select("svg"))
            if 1 <= count <= 5:
                hotel.stars = count
        coords = card.select_one("[data-coords]") or card
        try:
            lat, lon = map(float, coords.get("data-coords", "").split(","))
        except ValueError:
            continue
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            hotel.lat, hotel.lon = lat, lon


def parse_search_markdown(
    markdown: str,
    req: Requirements,
    *,
    data_mode: DataMode = DataMode.LIVE,
    retrieved_at: datetime | None = None,
) -> list[Hotel]:
    """Parse a Booking.com search-results markdown document into Hotel records."""
    retrieved_at = retrieved_at or datetime.now(timezone.utc)
    hotels: list[Hotel] = []
    seen_urls: set[str] = set()

    matches = list(_BLOCK_SPLIT.finditer(markdown))
    for idx, match in enumerate(matches):
        start = match.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(markdown)
        block = markdown[start:end]
        name = match.group("alt").strip()

        url_match = _RE["hotel_url"].search(block)
        if not url_match:
            continue
        source_url = url_match.group(0)
        if source_url in seen_urls:
            continue
        seen_urls.add(source_url)

        low = block.lower()
        flags = {key: (needle in low) for key, needle in _FLAGS.items()}

        # Price: prefer the explicit original/current pair, else the largest
        # "Rs. N" in the block that plausibly covers the whole stay.
        base_price: float | None = None
        pair = _RE["price_pair"].search(block)
        if pair:
            base_price = _num(pair.group(2))
        else:
            candidates = [_num(v) for v in _RE["price_any"].findall(block)]
            candidates = [c for c in candidates if c and c >= 1000]
            base_price = max(candidates) if candidates else None

        charges: list[Charge] = []
        missing: list[str] = []
        if base_price is not None:
            if flags["taxes_included"]:
                charges.append(
                    Charge(
                        label="Taxes and charges",
                        amount=0.0,
                        confidence="confirmed",
                        source="page states 'Includes taxes and charges'",
                    )
                )
            elif flags["taxes_excluded"]:
                missing.append("taxes_and_charges_amount_not_stated")
            else:
                missing.append("tax_inclusion_not_stated")
        else:
            missing.append("price_not_found")

        if flags["members_only"]:
            missing.append("price_requires_member_sign_in")

        distance_km: dict[str, float] = {}
        if (mi := _num(_first("distance_mi", block))) is not None:
            distance_km["city_centre"] = round(mi * 1.60934, 2)
        elif (km := _num(_first("distance_km", block))) is not None:
            distance_km["city_centre"] = km
        if req.near_airport and (distance := _RE["airport_distance"].search(block)):
            unit = distance[2].lower()
            scale = 1.60934 if unit.startswith("mile") else 0.001 if unit == "m" else 1
            distance_km["airport"] = round(float(distance[1]) * scale, 2)

        amenities: list[str] = []
        if (bed := _first("bed", block)):
            amenities.append(bed.strip())
        if flags["no_prepayment"]:
            amenities.append("No prepayment needed")
        if flags["near_metro"]:
            amenities.append("Metro access")

        rating = _num(_first("scored", block))
        hotels.append(
            Hotel(
                id=hashlib.sha1(source_url.encode()).hexdigest()[:12],
                name=name,
                stars=int(stars) if (stars := _first("stars", block)) else None,
                provider=PROVIDER,
                source_url=source_url,
                retrieved_at=retrieved_at,
                data_mode=data_mode,
                # Booking.com scores out of 10; normalise to 5 for cross-provider comparison.
                rating=round(rating / 2, 2) if rating is not None else None,
                review_count=int(_num(_first("reviews", block)) or 0) or None,
                room_type=_first("room_type", block),
                image_url=(img.group(1) if (img := _RE["image"].search(block)) else None),
                amenities=amenities,
                breakfast_included=flags["breakfast"] or None,
                free_cancellation=flags["free_cancellation"] or None,
                cancellation_policy=("Free cancellation" if flags["free_cancellation"] else None),
                base_price=base_price,
                currency=req.currency,
                charges=charges,
                distance_km=distance_km,
                missing_financials=missing,
            )
        )
    return hotels


def debug_stats(hotels: list[Hotel]) -> dict[str, Any]:
    """Coverage report - used by the probe to prove extraction quality."""
    total = len(hotels)
    def pct(n: int) -> str:
        return f"{n}/{total}" if total else "0/0"
    return {
        "total": total,
        "with_price": pct(sum(1 for h in hotels if h.base_price)),
        "with_rating": pct(sum(1 for h in hotels if h.rating)),
        "with_reviews": pct(sum(1 for h in hotels if h.review_count)),
        "with_room_type": pct(sum(1 for h in hotels if h.room_type)),
        "with_distance": pct(sum(1 for h in hotels if h.distance_km)),
        "with_image": pct(sum(1 for h in hotels if h.image_url)),
        "taxes_confirmed": pct(sum(1 for h in hotels if any(c.confidence == "confirmed" for c in h.charges))),
        "flagged_missing": pct(sum(1 for h in hotels if h.missing_financials)),
    }
