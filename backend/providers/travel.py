"""Read-only travel search. Only Olostep fetches provider pages."""
import json
import os
import re
from datetime import date, datetime, timedelta
from functools import lru_cache
from typing import Literal
from urllib.parse import quote, urlencode

import airportsdata
from bs4 import BeautifulSoup
from pydantic import BaseModel, ConfigDict, Field, model_validator

from providers import booking
from services import notices
from schemas.models import Requirements
from services.olostep import FETCHED_AT_KEY, OlostepClient, OlostepError


class Search(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, str_max_length=90)
    category: Literal["Hotels", "Flights", "Trains", "Restaurants"]
    auto_book: bool = False
    budget_total: int | None = Field(default=None, gt=0, strict=True)
    min_stars: int | None = Field(default=None, ge=1, le=5, strict=True)
    near_airport: bool = False
    origin: str = ""
    destination: str = Field(min_length=1)
    day: date
    until: date | None = None
    people: int = Field(ge=1, le=9)
    cuisine: str = ""
    time: str = Field(default="19:00", pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def validate_trip(self):
        if self.day < date.today():
            raise ValueError("Select a future date or today.")
        if self.category in ("Flights", "Trains"):
            if not self.origin or self.origin.casefold() == self.destination.casefold():
                raise ValueError("Choose two different cities.")
        if self.category == "Restaurants" and self.day == date.today() and self.time <= datetime.now().strftime("%H:%M"):
            raise ValueError("Choose a future dining time.")
        if self.category == "Hotels" and (not self.until or self.until <= self.day):
            raise ValueError("Check-out must be after check-in.")
        return self

    def stay(self):
        return Requirements(city=hotel_city(self.destination), check_in=self.day.isoformat(),
                            min_stars=self.min_stars, near_airport=self.near_airport,
                            check_out=self.until.isoformat(), guests=self.people, budget_total=self.budget_total)


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


@lru_cache(maxsize=1)
def airports():
    codes = airportsdata.load("IATA")
    # Some releases of airportsdata spell the city "Naqpur".
    codes["NAG"]["city"] = "Nagpur"
    cities = {}
    for key, info in codes.items():
        city = info["city"].casefold()
        cities[city] = key if city not in cities else None
    cities.update({"delhi": "DEL", "new delhi": "DEL", "mumbai": "BOM", "goa": "GOI",
                   "bangalore": "BLR", "bengaluru": "BLR", "kolkata": "CCU", "hyderabad": "HYD",
                   "chennai": "MAA", "pune": "PNQ", "dubai": "DXB", "singapore": "SIN"})
    # Cities with several airports are ambiguous above: use each city's main airport.
    cities.update({
        "london": "LHR", "paris": "CDG", "new york": "JFK", "berlin": "BER", "tokyo": "HND",
        "rome": "FCO", "milan": "MXP", "madrid": "MAD", "barcelona": "BCN", "lisbon": "LIS",
        "moscow": "SVO", "istanbul": "IST", "athens": "ATH", "vienna": "VIE", "zurich": "ZRH",
        "geneva": "GVA", "brussels": "BRU", "prague": "PRG", "warsaw": "WAW", "budapest": "BUD",
        "dublin": "DUB", "oslo": "OSL", "stockholm": "ARN", "helsinki": "HEL",
        "shanghai": "PVG", "beijing": "PEK", "seoul": "ICN", "osaka": "KIX",
        "bangkok": "BKK", "jakarta": "CGK", "kuala lumpur": "KUL", "doha": "DOH",
        "abu dhabi": "AUH", "tel aviv": "TLV", "cairo": "CAI", "nairobi": "NBO",
        "johannesburg": "JNB", "cape town": "CPT", "lagos": "LOS",
        "washington": "IAD", "chicago": "ORD", "houston": "IAH", "dallas": "DFW",
        "miami": "MIA", "orlando": "MCO", "denver": "DEN", "seattle": "SEA",
        "san francisco": "SFO", "los angeles": "LAX", "boston": "BOS", "detroit": "DTW",
        "toronto": "YYZ", "montreal": "YUL", "vancouver": "YVR",
        "sydney": "SYD", "melbourne": "MEL", "auckland": "AKL",
        "sao paulo": "GRU", "rio de janeiro": "GIG", "mexico city": "MEX",
    })
    return codes, cities


@lru_cache(maxsize=256)
def places(q, flight):
    if len(q) < 2:
        return []
    codes, _ = airports()
    popular = {"Delhi": "DEL", "Mumbai": "BOM", "Bengaluru": "BLR", "Goa": "GOI",
               "New Delhi": "DEL", "Chennai": "MAA", "Hyderabad": "HYD", "Kolkata": "CCU",
               "Nagpur": "NAG", "Jaipur": "JAI", "Pune": "PNQ", "Dehradun": "DED", "Paris": "CDG",
               "London": "LHR", "Dubai": "DXB", "Singapore": "SIN", "New York": "JFK"}
    if not flight:
        popular.update({"Positano": "", "Kyoto": "", "Manali": "", "Shimla": "", "Darjeeling": ""})
    matches = {}
    for name, code in [*popular.items(), *((v["city"], k) for k, v in codes.items())]:
        if not name or not (name.casefold().startswith(q) or code.casefold().startswith(q)):
            continue
        key = code if flight else name.casefold()
        matches.setdefault(key, dict(name=name, code=code if flight else "",
                                     country=codes.get(code, {}).get("country", "IT" if name=="Positano" else "JP" if name=="Kyoto" else "IN")))
        if len(matches) >= 7:
            break
    return list(matches.values())


def airport(name):
    codes, cities = airports()
    # City names first: "Goa" is also Genoa's IATA code (GOA), and a traveller who
    # types a place name means the place.
    code = cities.get(name.casefold()) or (name.upper() if name.upper() in codes else None)
    if not code:
        return None
    city = {"DEL": "new-delhi", "BLR": "bengaluru", "GOI": "goa"}.get(code, slug(codes[code]["city"]))
    return city, code


def hotel_city(name: str) -> str:
    name = name.strip()
    if name.casefold() in {"nagpur", "naqpur", "nag", "ngp"}:
        return "Nagpur"
    return name


def flight_link(route, day, people):
    return f"https://www.ixigo.com/search/result/flight/{route}/{day:%d%m%Y}//{people}/0/0/e"


def sources(q):
    a, b = q.origin, q.destination
    route = f"{a} to {b}"
    if q.category == "Hotels":
        url = booking.search_url(q.stay())
        return url, {"Booking.com": url}
    if q.category == "Restaurants":
        query = f"{q.cuisine} restaurants in {b}".strip()
        url = "https://www.google.com/maps/search/" + quote(query, safe="") + "?hl=en"
        params = urlencode(dict(term=f"{q.cuisine} {b}".strip(), covers=q.people,
                                dateTime=f"{q.day}T{q.time}:00"))
        return url, {"Google Maps": url, "OpenTable": "https://www.opentable.com/s?" + params}
    if q.category == "Trains":
        url = f"https://www.ixigo.com/by-train-rail/{slug(a)}-to-{slug(b)}-by-train"
        params = urlencode(dict(api=1, origin=a, destination=b, travelmode="transit"))
        return url, {"ixigo": url, "Transit directions": "https://www.google.com/maps/dir/?" + params,
                     "IRCTC": "https://www.irctc.co.in/nget/train-search"}
    params = urlencode(dict(q=f"One way flights from {route} on {q.day} for {q.people} adults"))
    links = {"Google Flights": "https://www.google.com/travel/flights?" + params}
    start, end = airport(a), airport(b)
    if not start or not end or start[1] == end[1]:
        return None, links
    links["ixigo"] = flight_link(f"{start[1]}/{end[1]}", q.day, q.people)
    return f"https://www.ixigo.com/cheap-flights/{start[0]}-{end[0]}-{start[1].lower()}-{end[1].lower()}", links


def trains(doc, q):
    for row in doc.select("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.select("td")]
        if len(cells) != 7:
            continue
        name, days, dep, arr, start, end, duration = cells
        number = re.search(r"\(\s*(\d{4,6})\s*\)", name)
        if not number or not re.fullmatch(r"\d\d:\d\d", dep):
            continue
        if q.day == date.today() and dep <= datetime.now().strftime("%H:%M"):
            continue
        weekdays = re.findall("mon|tue|wed|thu|fri|sat|sun", days.lower())
        if weekdays and q.day.strftime("%a").lower() not in weekdays:
            continue
        timing = re.search(r"(\d+)\s*(?::|h)\s*(\d+)", duration)
        minutes = int(timing[1])*60 + int(timing[2]) if timing else 99999
        yield dict(minutes=minutes, name=f"{dep} → {arr}   ·   {duration}", detail=f"{name} · {days} · {start} to {end}",
                   url=f"https://www.ixigo.com/trains/{number[1]}/seat-availability")


def restaurants(doc):
    for item in doc.select('[role="article"]'):
        link = item.select_one('a[aria-label][href^="https://www.google.com/maps/place/"]')
        if not link:
            continue
        parts = [x.get_text(" ", strip=True) for x in item.select(".W4Efsd") if not x.select_one(".W4Efsd")]
        detail = re.sub(r"·\s*[\ue000-\uf8ff]\s*", "", " · ".join(parts[:2]))
        rating = re.match(r"([1-5](?:\.\d+)?)\s*\(", detail)
        yield dict(rating=float(rating[1]) if rating else 0, name=link["aria-label"], detail=detail or "View on Google Maps", url=link["href"])


def flights(doc, q, fetched):
    start, end = airport(q.origin), airport(q.destination)
    if not start or not end:
        return
    route = f"{start[1]}/{end[1]}"
    fares = {}
    script = doc.select_one("#__NEXT_DATA__")
    if script:
        page = json.loads(script.get_text())["props"]["pageProps"]
        for item in page.get("outlookData") or []:
            if not isinstance(item, dict) or not item.get("fare"):
                continue
            try:
                day = datetime.strptime(str(item.get("date") or ""), "%d%m%Y").date()
                fare = int(float(str(item["fare"]).replace(",", "")))
            except (TypeError, ValueError):
                continue
            if fare <= 0:
                continue
            fares[day] = (fare, f"{item.get('airline') or ''} {item.get('flightNumber') or ''}".strip())
    # Some responses have the visible calendar only. Resolve the year against
    # the fetch timestamp, including December to January rollovers.
    for row in doc.select("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.select("td")]
        if len(cells) != 3 or not re.fullmatch(r"₹[\d,]+", cells[2]):
            continue
        for offset in range(-1, 65):
            day = fetched + timedelta(days=offset)
            if day.strftime("%d %b").lstrip("0") == cells[0].lstrip("0") and day.strftime("%a") == cells[1]:
                fares.setdefault(day, (int(cells[2][1:].replace(",", "")), ""))
                break
    for day in sorted(fares, key=lambda d: (abs((d-q.day).days), d)):
        if day < date.today() or abs((day-q.day).days) > 3:
            continue
        fare, carrier = fares[day]
        label = "Requested date" if day == q.day else "Nearby date"
        yield dict(day=day.isoformat(), price=fare, name=f"{day:%a, %d %b %Y} · from ₹{fare:,}",
                   detail=" · ".join(filter(None, [label, route.replace("/", " → "), carrier])),
                   url=flight_link(route, day, q.people))


PROVIDER_OF = {"Flights": "ixigo", "Trains": "ixigo", "Restaurants": "Google Maps"}
KIND_OF = {"Flights": "flight", "Trains": "train"}


def prepare_options(result, q, doc):
    """Rank options and attach each one's official booking link.

    Prices are only ever what the provider published. A train with no listed class
    fare has no price - it is not given an invented one - and restaurants have no
    price at all. Booking happens on the provider's site via /api/checkout."""
    rows = result["items"]
    route_fare = None
    if q.category == "Trains":
        fares = []
        for row in doc.select("tr"):
            fields = [cell.get_text(" ", strip=True) for cell in row.select("td")]
            if len(fields) == 2 and re.fullmatch(r"SL|[123]A|CC|EC|2S|3E|FC", fields[0], re.I):
                match = re.fullmatch(r"₹\s*([\d,]+)", fields[1])
                if match and (price := int(match[1].replace(",", ""))) > 0:
                    fares.append(price)
        route_fare = min(fares) if fares else None
        result["basis"] = (f"ixigo starting fare for this route · ₹{route_fare:,} per traveller. "
                           "Seat availability unknown." if route_fare
                           else "ixigo lists no class fare for this route. Check the fare on IRCTC.")
        rows.sort(key=lambda row: row["minutes"])
    elif q.category == "Restaurants":
        rows.sort(key=lambda row: -row["rating"])
        result["basis"] = "Google Maps does not confirm table availability or prices."

    eligible, excluded, over = [], [], []
    for row in rows:
        price = None
        if q.category == "Flights":
            if row["day"] != str(q.day) or row["price"] <= 0:
                continue
            price = row["price"]
            result["basis"] = "ixigo calendar fare per traveller. Final fare and seats are confirmed on ixigo."
        elif q.category == "Trains":
            price = route_fare
        row["price"] = price
        row["amount"] = price * q.people if price else None
        row["provider"] = PROVIDER_OF.get(q.category, "")
        row["book_url"] = row.get("url")
        row["bookable"] = q.category in KIND_OF and bool(row.get("url"))
        row["kind"] = KIND_OF.get(q.category)
        row["currency"] = "INR"
        if row["amount"] is not None and q.budget_total is not None and row["amount"] > q.budget_total:
            row["over_by"] = row["amount"] - q.budget_total
            excluded.append(row["amount"])
            over.append(row)
            continue
        eligible.append(row)
    if not eligible and excluded:
        result["items"] = []
        result["notice"] = notices.over_budget(min(excluded), q.budget_total)
        return
    # Options within budget come first. Over-budget options stay visible and are
    # marked with over_by; they are never auto-selected.
    result["items"] = eligible + over
    notes: list[str] = []
    if over:
        notes.append(f"{len(over)} option{'s' if len(over) != 1 else ''} over your "
                     f"₹{q.budget_total:,.0f} budget {'are' if len(over) != 1 else 'is'} marked.")
    if not eligible and q.category == "Flights":
        result["notice"] = "ixigo has no fare for your exact date. Try changing the departure date."
        return
    if result["recorded"]:
        notes.append("Recorded results. Prices may have changed - search live before booking.")
    if notes:
        result["notice"] = " ".join(notes)
    if q.auto_book and eligible and eligible[0]["bookable"]:
        result["best_option"] = 0


async def search(q: Search):
    url, links = sources(q)
    client = OlostepClient(use_cache=os.getenv("DATA_MODE") == "recorded")
    result = dict(links=links, items=[], notice="", fetched=None, recorded=client.use_cache)
    if not url:
        result["notice"] = "Enter two distinct airport codes (e.g. DEL and BOM) for fare comparisons."
    elif not client.configured and not client.use_cache:
        result["notice"] = "Add an Olostep key in Settings for in-app results, or search the provider directly."
    elif q.category != "Hotels":
        try:
            raw = await client.scrape(url, formats=["html"], country="IN", timeout=65,
                                      keep_scripts=q.category == "Flights",
                                      wait_before_scraping=3000 if q.category == "Restaurants" else None)
            result["fetched"] = raw[FETCHED_AT_KEY]
            doc = BeautifulSoup(raw["html_content"], "html.parser")
            if q.category == "Flights":
                rows = flights(doc, q, datetime.fromisoformat(result["fetched"]).date())
            elif q.category == "Trains":
                rows = trains(doc, q)
            else:
                rows = restaurants(doc)
            result["items"] = list(rows)[:40]
            if result["items"]:
                prepare_options(result, q, doc)
            else:
                result["notice"] = {
                    "Flights": "No fare near this date was published on the ixigo route page. Try another date.",
                    "Trains": "No upcoming trains matched this day. Try Indian city names or another weekday.",
                    "Restaurants": "Google Maps returned no readable listings. Try a broader area or remove the cuisine.",
                }[q.category]
        except OlostepError:
            result["notice"] = notices.fetch_problem(client)
        except (ValueError, KeyError, TypeError, AttributeError):
            result["notice"] = "The provider returned an unfamiliar format. Open the source to check."
        if client.calls:
            client.calls[-1].rows_extracted = len(result["items"])
            result["call"] = client.calls[-1].model_dump(mode="json")
    return result
