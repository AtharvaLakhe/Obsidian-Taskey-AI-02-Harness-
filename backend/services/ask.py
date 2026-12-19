"""Ask Taskey: route one free-text request to hotel, flight, train or trip.

The local model classifies and names places. Code decides the dates, checks every
place against the text and validates the result against the search form.
"""
from __future__ import annotations

import asyncio
import calendar
import logging
import re
from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel, Field, ValidationError

from harness.runtime import ToolSpec, runtime
from providers.travel import Search
from workflows.trip import TripPrefs, create_trip, position, tidy

router = APIRouter(prefix="/api", tags=["ask"])
ROUTES = ("hotel", "flight", "train", "trip", "unsupported")
UNSUPPORTED = ("Ask Taskey plans hotels, flights, trains and multi-city trips. "
               "For restaurants or anything else, use the search form.")

ROUTE_TOOL = ToolSpec(
    name="route_request",
    description="Classify a travel request and name the places in it",
    parameters={
        "type": "object",
        "properties": {
            "route": {"type": "string", "enum": list(ROUTES),
                      "description": "hotel: a stay in one city. flight or train: one journey. "
                                     "trip: several cities. unsupported: anything else."},
            "origin": {"type": "string", "description": "Departure city exactly as written, if stated"},
            "destination": {"type": "string", "description": "Main destination city exactly as written"},
            "destinations": {"type": "array", "items": {"type": "string"},
                             "description": "Every city to visit, in order, exactly as written"},
            "travellers": {"type": "integer", "description": "Number of travellers if stated"},
        },
        "required": ["route"],
    },
)
ROUTE_SYSTEM = (
    "You route travel requests for Taskey. Call route_request exactly once. Copy city names "
    "exactly as written. Never invent cities or traveller counts; omit what is not stated. "
    "Do not extract dates."
)

MONTH = (r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
         r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
ORD = r"(?:st|nd|rd|th)?"
DATE_RE = re.compile(
    rf"\b(?P<iso>(\d{{4}})-(\d{{1,2}})-(\d{{1,2}}))\b"
    rf"|\b(?P<num>(\d{{1,2}})[/.](\d{{1,2}})[/.](\d{{2,4}}))\b"
    rf"|\b(?P<dm>(\d{{1,2}}){ORD}(?:\s*(?:-|–|to|until|till)\s*(\d{{1,2}}){ORD})?\s+(?:of\s+)?{MONTH}\b(?:,?\s*(\d{{4}}))?)"
    rf"|\b(?P<md>{MONTH}\s+(\d{{1,2}}){ORD}\b(?:\s*(?:-|–|to|until|till)\s*(\d{{1,2}}){ORD}\b)?(?:,?\s*(\d{{4}}))?)"
    rf"|\b(?P<rel>day after tomorrow|tomorrow|today|tonight)\b"
    rf"|\b(?:next|this|on|coming)\s+(?P<wd>monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b"
    rf"|\bin\s+(?P<span>\d{{1,2}}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|a|an)\s+"
    rf"(?P<unit>days?|weeks?|months?|years?)\b"
    rf"|\bnext\s+(?P<next_unit>week|month|year)\b",
    re.I,
)
WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9}
NUMBER_WORDS = {**WORDS, "ten": 10, "eleven": 11, "twelve": 12}
BUDGET_RE = re.compile(
    r"(?:₹|rs\.?|inr)\s*([\d,]{3,9})\b|\bbudget(?:\s+of|\s+is)?\s*(?:₹|rs\.?|inr)?\s*([\d,]{3,9})\b",
    re.I,
)


def _month(name: str) -> int:
    return [m.casefold() for m in calendar.month_abbr].index(name[:3].casefold())


def _add_months(day: date, months: int) -> date:
    index = day.month - 1 + months
    year, month = day.year + index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def _day(year: int | None, month: int, day: int, today: date) -> date | None:
    try:
        value = date(year or today.year, month, day)
    except ValueError:
        return None
    if year is None and value < today:
        try:
            value = value.replace(year=value.year + 1)
        except ValueError:
            return None
    return value


def parse_dates(text: str, today: date | None = None) -> list[date]:
    """Every date the text states, in order. Deterministic: the model never supplies dates."""
    today = today or date.today()
    found: list[date | None] = []
    for m in DATE_RE.finditer(text):
        g = m.groups()
        if m["iso"]:
            found.append(_day(int(g[1]), int(g[2]), int(g[3]), today))
        elif m["num"]:
            year = int(g[7]) + (2000 if len(g[7]) == 2 else 0)
            found.append(_day(year, int(g[6]), int(g[5]), today))
        elif m["dm"]:
            month, year = _month(g[11]), int(g[12]) if g[12] else None
            found.append(_day(year, month, int(g[9]), today))
            if g[10]:
                found.append(_day(year, month, int(g[10]), today))
        elif m["md"]:
            month, year = _month(g[14]), int(g[17]) if g[17] else None
            found.append(_day(year, month, int(g[15]), today))
            if g[16]:
                found.append(_day(year, month, int(g[16]), today))
        elif m["rel"]:
            word = m["rel"].casefold()
            found.append(today + timedelta(days=2 if word.startswith("day after") else
                                           1 if word == "tomorrow" else 0))
        elif m["wd"]:
            target = list(calendar.day_name).index(m["wd"].title())
            ahead = (target - today.weekday()) % 7 or 7
            found.append(today + timedelta(days=ahead))
        elif m["span"]:
            raw = m["span"].casefold()
            amount = int(raw) if raw.isdigit() else 1 if raw in ("a", "an") else NUMBER_WORDS.get(raw)
            unit = m["unit"].casefold().rstrip("s")
            if amount:
                if unit == "day":
                    found.append(today + timedelta(days=amount))
                elif unit == "week":
                    found.append(today + timedelta(weeks=amount))
                elif unit == "month":
                    found.append(_add_months(today, amount))
                else:
                    found.append(_add_months(today, amount * 12))
        elif m["next_unit"]:
            unit = m["next_unit"].casefold()
            found.append(today + timedelta(weeks=1) if unit == "week" else
                         _add_months(today, 12 if unit == "year" else 1))
    return [d for d in found if d]


def parse_budget(text: str) -> int | None:
    """The rupee limit the text states, if any."""
    m = BUDGET_RE.search(text)
    if not m:
        return None
    raw = (m[1] or m[2]).replace(",", "")
    return int(raw) if raw.isdigit() and int(raw) > 0 else None


def parse_travellers(text: str) -> int | None:
    words = "|".join(WORDS)
    m = re.search(rf"\b(\d{{1,2}}|{words})\s+(?:people|persons|adults|travell?ers|passengers|pax|guests|of us)\b",
                  text, re.I)
    if m:
        value = int(m[1]) if m[1].isdigit() else WORDS[m[1].casefold()]
        return value if 1 <= value <= 9 else None
    if re.search(r"\b(?:solo|alone|just me|by myself)\b", text, re.I):
        return 1
    if re.search(r"\b(?:couple|me and my (?:wife|husband|partner|girlfriend|boyfriend))\b", text, re.I):
        return 2
    return None


STOP_WORDS = r"(?:to|on|for|via|in|and|from|next|this|tomorrow|today|by|with|starting|leaving|then|at|around|between|during|under|within|budget)"


def parse_route(text: str) -> tuple[str, str]:
    """(origin, destination) from 'from X to Y' or 'X to Y'. Empty when not stated."""
    place = r"([A-Za-z][A-Za-z.' ]{1,40}?)"
    end = rf"(?=\s+{STOP_WORDS}\b|\s*[,.;!?]|\s+\d|$)"
    m = re.search(rf"\bfrom\s+{place}\s+to\s+{place}{end}", text, re.I)
    if m:
        return tidy(m[1]), tidy(m[2])
    m = re.search(rf"\bto\s+{place}\s+from\s+{place}{end}", text, re.I)
    if m:
        return tidy(m[2]), tidy(m[1])
    origin = re.search(rf"\bfrom\s+{place}{end}", text, re.I)
    dest = re.search(rf"\b(?:to|in)\s+{place}{end}", text, re.I)
    return (tidy(origin[1]) if origin else ""), (tidy(dest[1]) if dest else "")


def grounded(name: Any, text: str) -> str:
    name = tidy(name)
    return name if name and position(name, text) >= 0 else ""


def decide(text: str, model_route: str | None, destinations: list[str]) -> str:
    t = text.casefold()
    if re.search(r"\b(?:trip|itinerary|tour|road ?trip|multi[- ]?city|backpacking)\b", t) or len(destinations) > 1:
        return "trip"
    flight = re.search(r"\b(?:flights?|fly|flying|airfare|plane|airlines?)\b", t)
    train = re.search(r"\b(?:trains?|rail|railways?|irctc)\b", t)
    if flight and not train:
        return "flight"
    if train and not flight:
        return "train"
    if flight and train:
        return model_route if model_route in ("flight", "train") else "flight"
    if re.search(r"\b(?:hotels?|stays?|staying|rooms?|resorts?|hostels?|accommodation|homestays?|villas?|"
                 r"check[- ]?in|nights?)\b", t):
        return "hotel"
    if re.search(r"\b(?:restaurants?|dinner|lunch|table|cafes?|food|eat)\b", t):
        return "unsupported"
    return model_route if model_route in ROUTES else "unsupported"


class AskRequest(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


_jobs: set[asyncio.Task] = set()


def _keep(job: asyncio.Task) -> asyncio.Task:
    _jobs.add(job)
    job.add_done_callback(_jobs.discard)
    return job


async def classify(text: str) -> dict[str, Any]:
    try:
        session = runtime.create_session()
        return await runtime.structured(session, system=ROUTE_SYSTEM, prompt=text, tool=ROUTE_TOOL) or {}
    except Exception as exc:
        logging.warning("ask classification failed (%s)", type(exc).__name__)
        return {}


async def ask(text: str) -> dict[str, Any]:
    text = " ".join(text.split())
    out: dict[str, Any] = {"route": "unsupported", "task_id": None, "trip_id": None, "search": None, "message": ""}
    model = await classify(text)
    origin, destination = parse_route(text)
    origin = grounded(origin, text) or grounded(model.get("origin"), text)
    destination = grounded(destination, text) or grounded(model.get("destination"), text)
    destinations = [d for d in dict.fromkeys(grounded(x, text) for x in (model.get("destinations") or [])
                                             if isinstance(x, str)) if d and d.casefold() != origin.casefold()]
    travellers = parse_travellers(text)
    if travellers is None and isinstance(model.get("travellers"), int) and 1 <= model["travellers"] <= 9:
        travellers = model["travellers"]
    dates = [d for d in parse_dates(text) if d >= date.today()]
    route = decide(text, model.get("route"), destinations)
    out["route"] = route
    out["model"] = bool(model)

    if route == "unsupported":
        out["message"] = UNSUPPORTED
        return out

    if route == "hotel":
        from workflows.orchestrator import orchestrator

        task = await orchestrator.create_task(text)
        task.worker = _keep(asyncio.create_task(orchestrator.run_understanding(task)))
        out["task_id"] = task.id
        return out

    if route in ("flight", "train"):
        destination = destination or (destinations[0] if destinations else "")
        fields = {"category": "Flights" if route == "flight" else "Trains", "origin": origin,
                  "destination": destination, "day": dates[0].isoformat() if dates else None,
                  "people": travellers or 1}
        budget_total = parse_budget(text)
        if budget_total:
            fields["budget_total"] = budget_total
        missing = [k for k in ("origin", "destination", "day") if not fields[k]]
        try:
            out["search"] = Search.model_validate(fields).model_dump(mode="json")
        except ValidationError as exc:
            out["search"] = fields
            out["missing"] = missing
            labels = {"origin": "where you leave from", "destination": "where you are going", "day": "a travel date"}
            out["message"] = ("Add " + ", ".join(labels[k] for k in missing) + "." if missing
                              else exc.errors()[0]["msg"].removeprefix("Value error, "))
        return out

    # trip
    t = text.casefold()
    transport = ("train" if re.search(r"\btrains?\b", t) and not re.search(r"\bfl(?:y|ights?)\b", t)
                 else "flight" if re.search(r"\bfl(?:y|ights?)\b", t) else
                 "fastest" if "fastest" in t else "cheapest")
    each = re.search(r"\b(\d{1,2})\s*nights?\s*(?:each|per|in each|everywhere)\b", text, re.I)
    budget_total = parse_budget(text)
    prefs = {"origin": origin, "travellers": travellers or 1, "transport": transport,
             "default_nights": int(each[1]) if each and 1 <= int(each[1]) <= 30 else 2,
             "budget_total": budget_total,
             "return_home": bool(origin)}
    if not dates:
        out["prefs"] = prefs
        out["missing"] = ["start_date"]
        out["message"] = "Add a start date, such as 10 March, to plan this trip."
        return out
    trip = await create_trip(TripPrefs(start_date=dates[0], **prefs), text,
                             {"kind": "ask", "name": "", "chars": len(text)})
    out["trip_id"] = trip.id
    return out


@router.post("/ask")
async def post_ask(body: AskRequest) -> dict[str, Any]:
    return await ask(body.text)
