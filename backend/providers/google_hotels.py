"""Read public Google Hotels comparison pages through Olostep.

Provider links are evidence for attribution only. Never request, render or
open a redirect URL extracted from a rate. Users review the Google price page.
"""
import asyncio
import hashlib
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from urllib.parse import parse_qs, quote, urlsplit

from bs4 import BeautifulSoup

from schemas.models import DataMode, Hotel, Requirements, SiteRate, VerificationResult
from services.olostep import FETCHED_AT_KEY, OlostepClient, OlostepError

PROVIDER = "Google Hotels"
MAX_PROPERTIES = 3
ORIGIN = "https://www.google.com"
MONTHS = "January February March April May June July August September October November December".split()
# Exact destination host AND visible label must agree. No wildcard subdomains.
SITES = {
    "www.booking.com": ("Booking.com",),
    "www.agoda.com": ("Agoda", "Agoda.com"),
    "www.easemytrip.com": ("EaseMyTrip", "EaseMyTrip.com"),
    "www.makemytrip.com": ("MakeMyTrip", "MakeMyTrip.com"),
    "www.goibibo.com": ("Goibibo", "Goibibo.com"),
    "www.expedia.com": ("Expedia", "Expedia.com"),
    "www.expedia.co.in": ("Expedia", "Expedia.co.in"),
    "www.hotels.com": ("Hotels.com",),
    "in.hotels.com": ("Hotels.com",),
    "www.trip.com": ("Trip.com",),
    "in.trip.com": ("Trip.com",),
    "www.yatra.com": ("Yatra", "Yatra.com"),
    "www.cleartrip.com": ("Cleartrip", "Cleartrip.com"),
    "www.hometogo.com": ("HomeToGo",),
}


def search_url(req: Requirements) -> str:
    def day(value):
        d = date.fromisoformat(value)
        return f"{MONTHS[d.month - 1]} {d.day} {d.year}"

    query = (f"Hotels in {req.city} {day(req.check_in)} to {day(req.check_out)} "
             f"for {req.guests} adult" + ("s" if req.guests != 1 else ""))
    return f"{ORIGIN}/travel/hotels?q={quote(query, safe='')}&currency=INR&hl=en&gl=IN"


def matches_stay(doc, req):
    dates = {node["data-default-days"] for node in doc.select("[data-default-days]")}
    guests = {node["aria-label"] for node in doc.select('[aria-label^="Number of travelers."]')}
    return (dates == {f"{req.check_in},{req.check_out}"}
            and guests == {f"Number of travelers. Current number of travelers is {req.guests}."})


@dataclass
class Property:
    name: str
    url: str
    stars: int | None
    rating: float | None
    reviews: int | None
    image: str | None


def candidates(html: str, req: Requirements) -> list[Property]:
    doc = BeautifulSoup(html, "html.parser")
    city = req.city.split(",")[0].strip().casefold()
    if not matches_stay(doc, req) or not any(
        re.search(r"(?<!\w)" + re.escape(city) + r"(?!\w)", h.text.casefold()) for h in doc.select("h1")
    ):
        return []
    items = {}
    selector = 'a[aria-label^="View prices for "]'
    for link in doc.select(selector):
        name = link["aria-label"].removeprefix("View prices for ").strip()
        path = link.get("href", "")
        if not name or name.casefold() in items or not re.fullmatch(r"/travel/search\?[a-zA-Z0-9&=%._+-]+", path):
            continue
        params = parse_qs(urlsplit(path).query)
        if not params.get("qs") or params.keys() - {"q", "qs", "currency", "hl", "gl", "ved", "ts", "ap"}:
            continue
        # Find just this card, independent of Google's generated CSS class names.
        card = link.parent
        while card.parent and name not in card.get_text(" ", strip=True):
            card = card.parent
        if len(card.select(selector)) != 1:
            continue
        text = card.get_text(" ", strip=True)
        star = re.search(r"\b([1-5])-star hotel\b", text)
        stars = int(star[1]) if star else None
        review = card.select_one('[aria-label*="out of 5 stars from"]')
        match = re.match(r"([0-4](?:\.\d+)?|5(?:\.0+)?) out of 5 stars from (\d[\d,]*) reviews?",
                         review["aria-label"]) if review else None
        rating = float(match[1]) if match else None
        reviews = int(match[2].replace(",", "")) if match else None
        if ((req.min_stars and (stars or 0) < req.min_stars) or
                (req.min_rating and (rating or 0) < req.min_rating)):
            continue
        # The carousel is adjacent to the name in some page layouts.
        image = None
        for block in (card, card.parent, card.parent.parent):
            if not block or len(block.select(selector)) != 1:
                break
            image = block.select_one('img[alt="Photo 1"][src^="https://lh3.googleusercontent.com/"]')
            if image:
                break
        items[name.casefold()] = Property(name, ORIGIN + path, stars, rating, reviews, image["src"] if image else None)
    return list(items.values())


def rate(link) -> SiteRate | None:
    parts = list(link.stripped_strings)
    label = "Stay total with taxes + fees"
    if label not in parts or re.search(r"sign.in|log.in|member|mobile.only|sponsored", " ".join(parts), re.I):
        return None
    destinations = parse_qs(urlsplit(link["href"]).query).get("pcurl", [])
    if len(destinations) != 1:
        return None
    try:
        dest = urlsplit(destinations[0])
    except ValueError:
        return None
    names = SITES.get(dest.netloc.lower(), ())
    if dest.scheme != "https" or parts[0].casefold() not in {n.casefold() for n in names}:
        return None
    # The observed layout has four amounts. Only the final one is for all nights.
    amounts = parts[parts.index(label) + 1:]
    if len(amounts) != 5 or amounts[-1] != "Visit site" or not all(
        re.fullmatch(r"₹\s*(?:\d{1,2}(?:,\d\d)+,\d{3}|\d{1,3}(?:,\d{3})+|\d+)", s)
        for s in amounts[:4]
    ):
        return None
    total = int(amounts[3][1:].replace(",", ""))
    if total > 0:
        return SiteRate(provider=names[0], total=total)
    return None


def parse_prices(result, prop: Property, req: Requirements, mode: DataMode) -> Hotel | None:
    doc = BeautifulSoup(result.get("html_content") or "", "html.parser")
    if not matches_stay(doc, req) or prop.name not in {h.get_text(" ", strip=True) for h in doc.select("h1")}:
        return None
    rates = {}
    for link in doc.select('a[href^="/travel/lodging/clk?"]'):
        offer = rate(link)
        if offer and (offer.provider not in rates or offer.total < rates[offer.provider].total):
            rates[offer.provider] = offer
    if not rates:
        return None
    ordered = sorted(rates.values(), key=lambda r: (r.total, r.provider))
    return Hotel(
        id="gh-" + hashlib.sha256(prop.url.encode()).hexdigest()[:12],
        name=prop.name, source_url=prop.url, comparison_url=prop.url, comparison_only=True,
        provider=ordered[0].provider, site_rates=ordered, base_price=ordered[0].total,
        stars=prop.stars, rating=prop.rating, review_count=prop.reviews, image_url=prop.image,
        verification=VerificationResult.PARTIALLY_VERIFIED,
        retrieved_at=datetime.fromisoformat(result[FETCHED_AT_KEY]), data_mode=mode,
    )


async def search(client: OlostepClient, req: Requirements, mode: DataMode,
                 safe_point: Callable[[], Awaitable[None]] | None = None) -> tuple[list[Hotel], str]:
    if req.rooms != 1 or req.currency != "INR":
        return [], "Site comparison requires one room and INR."
    if req.breakfast_required or req.free_cancellation_required:
        return [], "Site comparison skipped because room terms need direct confirmation."

    async def fetch(url):
        if safe_point:
            await safe_point()
        result = await client.scrape(url, formats=["markdown", "html"], country="IN", timeout=55)
        if safe_point:
            await safe_point()
        return result

    try:
        page = await fetch(search_url(req))
        items = await asyncio.to_thread(candidates, page.get("html_content") or "", req)
    except (OlostepError, ValueError, TypeError):
        return [], "Google Hotels was unavailable."
    if not items:
        return [], "No Google Hotels results matched the destination, dates, guests and filters."
    if req.near_airport:
        items.sort(key=lambda p: "airport" not in p.name.casefold())

    async def prices(prop):
        try:
            result = await fetch(prop.url)
            return await asyncio.to_thread(parse_prices, result, prop, req, mode)
        except (OlostepError, ValueError, TypeError, KeyError):
            return None

    selected = items[:MAX_PROPERTIES]
    hotels = [h for h in await asyncio.gather(*(prices(p) for p in selected)) if h]
    return hotels, f"Google Hotels returned usable rates for {len(hotels)} of {len(selected)} properties checked."
