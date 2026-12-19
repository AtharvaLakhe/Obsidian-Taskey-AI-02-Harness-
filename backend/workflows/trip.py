"""Multi-destination trip planner.

Division of labour:
- The local LLM (through the DSH runtime) reads the user's document into stops.
- Code checks every place against the source text, does every date and every sum.
- One agent per leg (ixigo via Olostep) and one per stop (the existing hotel
  pipeline) run concurrently. A failed leg or stop is reported, never filled in.
Nothing here books anything.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Literal

from bs4 import BeautifulSoup
from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field, ValidationError, field_validator

from harness.runtime import ToolSpec, runtime
from providers import travel
from schemas.models import AgentState, AgentStatus, Hotel, Requirements
from services.documents import MAX_BYTES, MAX_CHARS, DocumentError, extract_text
from services.events import bus
from services.olostep import FETCHED_AT_KEY, MissingKeyError, OlostepClient, OlostepError

CONCURRENCY = 4
MAX_STOPS = 8
MODEL_CHARS = 6000
IRCTC_NOTICE = ("Trains need your IRCTC login at checkout. Taskey prefills the journey and hands "
                "the window to you at login. It cannot pass a captcha or OTP.")
FLIGHT_NOTICE = ("Flight prices are ixigo calendar starting fares per traveller for the exact date. "
                 "Departure times, seats and the final fare are confirmed on the provider.")

STOPS_TOOL = ToolSpec(
    name="extract_stops",
    description="List the cities a traveller will stay in, in the order the text gives them",
    parameters={
        "type": "object",
        "properties": {
            "stops": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "city": {"type": "string", "description": "City or town exactly as written in the text"},
                        "nights": {"type": "integer", "description": "Nights in this city, only if the text states it"},
                        "attractions": {"type": "array", "items": {"type": "string"},
                                        "description": "Sights in this city named in the text, copied exactly"},
                    },
                    "required": ["city"],
                },
            },
        },
        "required": ["stops"],
    },
)

STOPS_SYSTEM = (
    "You read a traveller's notes and list the cities they will stay in. Call extract_stops "
    "exactly once. Keep the order of the text. Use only places that appear in the text and copy "
    "their names exactly. Forts, palaces, temples, lakes, beaches, museums and markets go under "
    "attractions of their city, never as a stop. Set nights only when the text states a number of "
    "nights for that city. Never add a city, stopover or attraction that is not in the text."
)

# Towns without an IATA entry that the deterministic fallback should still recognise.
EXTRA_CITIES = {"rishikesh", "manali", "shimla", "darjeeling", "munnar", "ooty", "hampi", "pushkar",
                "mussoorie", "kochi", "alleppey", "alappuzha", "mysore", "mysuru", "gangtok", "leh",
                "nainital", "kasol", "coorg", "pondicherry", "puducherry", "mount abu", "ranthambore",
                "jim corbett", "khajuraho", "positano", "kyoto", "florence", "venice", "rome"}
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10}


class TripPrefs(BaseModel):
    origin: str = Field(default="", max_length=60)
    start_date: date
    travellers: int = Field(default=1, ge=1, le=9)
    transport: Literal["flight", "train", "cheapest", "fastest"] = "cheapest"
    default_nights: int = Field(default=2, ge=1, le=30)
    budget_total: int | None = Field(default=None, gt=0)
    return_home: bool = True

    @field_validator("origin")
    @classmethod
    def strip_origin(cls, value: str) -> str:
        return " ".join(value.split())

    @field_validator("start_date")
    @classmethod
    def future(cls, value: date) -> date:
        if value < date.today():
            raise ValueError("Choose a start date from today onwards.")
        return value


class ChooseRequest(BaseModel):
    leg: int | None = None
    option_id: str | None = None
    stop: int | None = None
    hotel_id: str | None = None


# -- deterministic text checks ------------------------------------------------

def normalize(text: str) -> str:
    return " ".join(re.sub(r"[^\w]+", " ", (text or "").casefold()).split())


def tidy(name: Any) -> str:
    return " ".join(str(name or "").strip(" \t\n-*•:,.;").split())[:60] if isinstance(name, str) else ""


def position(name: str, text: str) -> int:
    """Index of a whole-word, case-insensitive mention in the normalized text, or -1."""
    key = normalize(name)
    if not key:
        return -1
    padded = f" {normalize(text)} "
    found = padded.find(f" {key} ")
    return found


def _nights(fragment: str) -> set[int]:
    words = "|".join(NUMBER_WORDS)
    found = set()
    for match in re.finditer(rf"\b(\d{{1,2}}|{words})\s*(?:-\s*)?nights?\b", fragment, re.I):
        raw = match[1].casefold()
        value = int(raw) if raw.isdigit() else NUMBER_WORDS[raw]
        if 1 <= value <= 30:
            found.add(value)
    return found


def stated_nights(text: str, city: str, model_nights: Any) -> int | None:
    """Nights stated next to this city in the text. The model's figure is only accepted
    when the text says it."""
    clauses = re.split(r"\n|[.;,|]|\bthen\b|→|->|—", text, flags=re.I)
    near = set()
    for clause in clauses:
        if position(city, clause) >= 0:
            near |= _nights(clause)
    model = model_nights if isinstance(model_nights, int) and not isinstance(model_nights, bool) else None
    if model in near:
        return model
    if len(near) == 1:
        return next(iter(near))
    if model is not None and model in _nights(text):
        return model
    return None


def ground_stops(raw: Any, text: str, prefs: TripPrefs) -> tuple[list[dict[str, Any]], list[str]]:
    """Keep only places the text names, in the text's order. Returns (stops, dropped)."""
    dropped: list[str] = []
    stops: list[dict[str, Any]] = []
    seen: set[str] = set()
    origin = normalize(prefs.origin)
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        city = tidy(item.get("city"))
        if not city:
            continue
        pos = position(city, text)
        key = normalize(city)
        if pos < 0:
            dropped.append(city)
            continue
        if key in seen or key == origin:
            continue
        seen.add(key)
        attractions: list[str] = []
        for value in item.get("attractions") or []:
            name = tidy(value)
            if not name or normalize(name) == key or name in attractions:
                continue
            if position(name, text) < 0:
                dropped.append(name)
                continue
            attractions.append(name)
        nights = stated_nights(text, city, item.get("nights"))
        stops.append(dict(city=city, pos=pos, nights=nights or prefs.default_nights,
                          nights_stated=nights is not None, attractions=attractions[:6]))
    stops.sort(key=lambda s: s["pos"])
    return stops[:MAX_STOPS], dropped


def fallback_stops(text: str) -> list[dict[str, Any]]:
    """No model: read city names that start a line or an arrow-separated segment."""
    _, cities = travel.airports()
    known = set(cities) | EXTRA_CITIES
    found = []
    for line in text.splitlines():
        for segment in re.split(r"→|->|—|\|", line):
            segment = re.sub(r"^\s*(?:[-*•>]+|\d+[.)]|day\s*\d+\s*[:.-]?)\s*", "", segment, flags=re.I)
            segment = re.sub(r"^\s*(?:\d+|" + "|".join(NUMBER_WORDS) + r")\s*nights?\s*(?:in|at)?\s*",
                             "", segment, flags=re.I)
            head = re.split(r"\s*(?:[-–:(,]|\bfor\b|\bfrom\b|\bvisit\w*\b|\bsee\b)\s*", segment.strip(), maxsplit=1)[0]
            if head.casefold() in known and len(head) > 2:
                found.append({"city": head, "attractions": []})
    return found


def schedule(stops: list[dict[str, Any]], start: date) -> None:
    day = start
    for stop in stops:
        stop["check_in"] = day.isoformat()
        day = day + timedelta(days=stop["nights"])
        stop["check_out"] = day.isoformat()


def build_legs(stops: list[dict[str, Any]], origin: str, return_home: bool) -> list[dict[str, Any]]:
    hops: list[tuple[str, str, str]] = []
    if origin and stops:
        hops.append((origin, stops[0]["city"], stops[0]["check_in"]))
    for before, after in zip(stops, stops[1:]):
        hops.append((before["city"], after["city"], after["check_in"]))
    if origin and return_home and stops:
        hops.append((stops[-1]["city"], origin, stops[-1]["check_out"]))
    return [{"index": i, "from": a, "to": b, "date": d, "mode": None, "status": "pending",
             "options": [], "chosen": None, "notice": ""} for i, (a, b, d) in enumerate(hops)]


# -- provider calls (patched in tests) ---------------------------------------

def resolve_airport(city: str) -> str | None:
    """IATA code, preferring the city name so 'Goa' is not read as Genoa's code."""
    codes, cities = travel.airports()
    code = cities.get(city.casefold())
    if code:
        return code
    match = travel.airport(city)
    return match[1] if match else None


def fetch_problem(exc: Exception) -> str:
    if isinstance(exc, MissingKeyError):
        return "Add an Olostep key in Settings to search ixigo."
    if isinstance(exc, OlostepError):
        return "Olostep could not load the ixigo page. Try again later."
    return "ixigo returned an unfamiliar format. Open the provider to check."


async def fetch_mode(client: OlostepClient, leg: dict[str, Any], mode: str, people: int) -> tuple[list[dict], str]:
    """Real ixigo options for one leg and mode, or ([], reason). Never invents one."""
    day = date.fromisoformat(leg["date"])
    try:
        if mode == "flight":
            a, b = resolve_airport(leg["from"]), resolve_airport(leg["to"])
            if not a or not b:
                missing = leg["from"] if not a else leg["to"]
                return [], f"No airport found for {missing}."
            if a == b:
                return [], f"{leg['from']} and {leg['to']} share an airport."
            q = travel.Search(category="Flights", origin=a, destination=b, day=day, people=people)
            url, _ = travel.sources(q)
            if not url:
                return [], "ixigo has no fare page for this route."
            raw = await client.scrape(url, formats=["html"], country="IN", timeout=65, keep_scripts=True)
            doc = BeautifulSoup(raw.get("html_content") or "", "html.parser")
            fetched = datetime.fromisoformat(raw[FETCHED_AT_KEY]).date()
            rows = [r for r in travel.flights(doc, q, fetched) if r["day"] == q.day.isoformat() and r["price"] > 0]
            options = []
            for k, row in enumerate(rows):
                parts = row["detail"].split(" · ")
                options.append(dict(
                    id=f"leg{leg['index']}-flight-{k}", mode="flight", kind="flight", provider="ixigo",
                    carrier=parts[2] if len(parts) > 2 else "", depart=None, arrive=None, duration_min=None,
                    price=row["price"], price_total=row["price"] * people, currency="INR",
                    book_url=row["url"], bookable=True, estimated=True, route=f"{a} → {b}",
                    basis="ixigo calendar starting fare per traveller"))
            return options, "" if options else "ixigo published no fare for this exact date."

        q = travel.Search(category="Trains", origin=leg["from"], destination=leg["to"], day=day, people=people)
        url, _ = travel.sources(q)
        raw = await client.scrape(url, formats=["html"], country="IN", timeout=65)
        doc = BeautifulSoup(raw.get("html_content") or "", "html.parser")
        rows = sorted(travel.trains(doc, q), key=lambda r: r["minutes"])[:5]
        fares = []
        for row in doc.select("tr"):
            cells = [c.get_text(" ", strip=True) for c in row.select("td")]
            if len(cells) == 2 and re.fullmatch(r"SL|[123]A|CC|EC|2S|3E|FC", cells[0], re.I):
                match = re.fullmatch(r"₹\s*([\d,]+)", cells[1])
                if match and int(match[1].replace(",", "")) > 0:
                    fares.append(int(match[1].replace(",", "")))
        fare = min(fares) if fares else None
        options = []
        for k, row in enumerate(rows):
            times = re.findall(r"\d\d:\d\d", row["name"])
            number = re.search(r"/trains/(\d+)/", row["url"])
            minutes = row["minutes"] if row["minutes"] < 99999 else None
            # Days after departure that the train arrives, from the departure time and duration.
            offset = ((int(times[0][:2]) * 60 + int(times[0][3:]) + minutes) // 1440
                      if times and minutes else None)
            options.append(dict(
                id=f"leg{leg['index']}-train-{number[1] if number else k}", mode="train", kind="train", provider="ixigo",
                carrier=row["detail"].split(" · ")[0], depart=times[0] if times else None,
                arrive=times[1] if len(times) > 1 else None,
                duration_min=minutes, arrive_day_offset=offset,
                price=fare, price_total=fare * people if fare else None, currency="INR",
                book_url=row["url"], bookable=True, estimated=True, irctc_login_required=True,
                basis=("ixigo starting fare for this route, lowest class" if fare
                       else "No class fare listed on ixigo. Price unknown.")))
        if not options:
            return [], "ixigo listed no train running on this weekday."
        return options, "" if fare else "ixigo listed trains but no fare. Price unknown."
    except (OlostepError, ValueError, KeyError, TypeError, AttributeError, ValidationError) as exc:
        if not isinstance(exc, OlostepError):
            logging.warning("leg %s %s parse failed (%s)", leg["index"], mode, type(exc).__name__)
        return [], fetch_problem(exc)


async def run_hotel_search(trip: "Trip", stop: dict[str, Any]) -> dict[str, Any]:
    """One stop through the existing hotel pipeline, near the stop's attractions."""
    from workflows.orchestrator import orchestrator

    req = Requirements(city=travel.hotel_city(stop["city"]), check_in=stop["check_in"],
                       check_out=stop["check_out"], nights=stop["nights"], guests=trip.prefs.travellers,
                       attractions=stop["attractions"])
    task = await orchestrator.create_task(
        f"Hotel in {stop['city']}, {stop['check_in']} to {stop['check_out']} (trip {trip.id})")
    stop["hotels"]["task_id"] = task.id
    forward, aid = task.olostep.on_call, f"stay_{stop['index']}"

    async def on_call(call):
        if forward:
            await forward(call)
        await bus.emit(trip.id, aid, trip.agents[aid].name if aid in trip.agents else aid, "olostep_call",
                       f"Olostep {call.mode} {call.http_status or 'ERR'}",
                       status="completed" if call.ok else "failed", provider="Olostep",
                       data=call.model_dump(mode="json"))

    task.olostep.on_call = on_call
    # Its own worker, so stopping the hotel task never cancels the rest of the trip.
    task.worker = asyncio.create_task(orchestrator.run_understanding(task, req))
    await asyncio.wait([task.worker])
    picks = []
    for hotel in task.recommendations.values():
        if hotel and all(h.id != hotel.id for h in picks):
            picks.append(hotel)
    notice = ""
    if not picks:
        notice = task.error or " ".join(task.explanation) or task.hotel_coverage or "No stay matched these dates."
    return {"task_id": task.id, "hotels": picks, "notice": notice.strip()}


# -- trip state ---------------------------------------------------------------

class Trip:
    def __init__(self, prefs: TripPrefs, text: str, source: dict[str, Any]) -> None:
        self.id = "tr_" + uuid.uuid4().hex[:8]
        self.prefs = prefs
        self.text = text
        self.source = source
        self.state = "extracting"
        self.stops: list[dict[str, Any]] = []
        self.legs: list[dict[str, Any]] = []
        self.notices: list[str] = []
        self.hotels: dict[int, dict[str, Hotel]] = {}
        self.totals: dict[str, Any] = dict(transport=0, stays=0, grand=0, estimated=True,
                                           within_budget=None, missing=[])
        self.agents: dict[str, AgentState] = {}
        self.error: str | None = None
        self.created_at = datetime.now(timezone.utc)
        self.session = runtime.create_session(self.id)
        self.worker: asyncio.Task | None = None
        self.add_agent("trip_planner", "Trip Planner", "Reads your places and plans the route", ["extract_stops"])

    def add_agent(self, aid: str, name: str, responsibility: str, tools: list[str]) -> AgentState:
        self.agents[aid] = AgentState(id=aid, name=name, responsibility=responsibility, allowed_tools=tools)
        return self.agents[aid]

    def note(self, message: str) -> None:
        if message and message not in self.notices:
            self.notices.append(message)

    def snapshot(self) -> dict[str, Any]:
        stops = []
        for s in self.stops:
            h = s["hotels"]
            stops.append({
                "index": s["index"], "city": s["city"], "nights": s["nights"],
                "nights_stated": s["nights_stated"], "check_in": s["check_in"], "check_out": s["check_out"],
                "attractions": s["attractions"],
                "hotels": {"status": h["status"], "task_id": h["task_id"], "notice": h["notice"],
                           "chosen": h["chosen"],
                           "top": [x.model_dump(mode="json") for x in self.hotels.get(s["index"], {}).values()]},
            })
        return {
            "trip_id": self.id, "state": self.state, "source": self.source,
            "prefs": self.prefs.model_dump(mode="json"), "stops": stops, "legs": self.legs,
            "agents": [a.model_dump(mode="json") for a in self.agents.values()],
            "totals": self.totals, "notices": self.notices, "error": self.error,
        }


class TripPlanner:
    def __init__(self) -> None:
        self.trips: dict[str, Trip] = {}
        self.jobs: set[asyncio.Task] = set()

    def get(self, trip_id: str) -> Trip | None:
        return self.trips.get(trip_id)

    def start(self, trip: Trip) -> None:
        trip.worker = asyncio.create_task(self.run(trip))
        self.jobs.add(trip.worker)
        trip.worker.add_done_callback(self.jobs.discard)

    async def create(self, prefs: TripPrefs, text: str, source: dict[str, Any]) -> Trip:
        trip = Trip(prefs, text, source)
        self.trips[trip.id] = trip
        await bus.emit(trip.id, "trip_planner", "Trip Planner", "trip_created", "Trip received",
                       data={"source": source, "prefs": prefs.model_dump(mode="json")})
        return trip

    # -- agent bookkeeping ---------------------------------------------------

    async def _start(self, trip: Trip, aid: str, what: str, event: str | None = None, **data: Any) -> None:
        agent = trip.agents[aid]
        agent.status, agent.current_task = AgentStatus.RUNNING, what
        agent.started_at = datetime.now(timezone.utc)
        await bus.emit(trip.id, aid, agent.name, "agent_started", what)
        if event:
            await bus.emit(trip.id, aid, agent.name, event, what, data=data)

    async def _finish(self, trip: Trip, aid: str, what: str, ok: bool, event: str | None = None, **data: Any) -> None:
        agent = trip.agents[aid]
        agent.status = AgentStatus.COMPLETED if ok else AgentStatus.FAILED
        agent.current_task = what
        agent.completed_at = datetime.now(timezone.utc)
        agent.output.update(data)
        if not ok:
            agent.error = what
        status = "completed" if ok else "failed"
        if event:
            await bus.emit(trip.id, aid, agent.name, event, what, status=status, data=data)
        await bus.emit(trip.id, aid, agent.name, "agent_completed" if ok else "agent_failed", what,
                       status=status, data=data)

    # -- pipeline -------------------------------------------------------------

    async def extract(self, trip: Trip) -> None:
        await self._start(trip, "trip_planner", "Reading your list of places")
        raw = None
        used_model = False
        try:
            args = await runtime.structured(
                trip.session, system=STOPS_SYSTEM, prompt=trip.text[:MODEL_CHARS], tool=STOPS_TOOL)
            raw = (args or {}).get("stops")
            used_model = isinstance(raw, list)
        except Exception as exc:
            logging.warning("stop extraction failed (%s)", type(exc).__name__)
        if len(trip.text) > MODEL_CHARS:
            trip.note(f"Only the first {MODEL_CHARS:,} characters were read by the local model.")
        stops, dropped = ground_stops(raw, trip.text, trip.prefs)
        if not stops:
            fallback, _ = ground_stops(fallback_stops(trip.text), trip.text, trip.prefs)
            if fallback:
                stops = fallback
                trip.note("The local model was unavailable or found no cities. Stops were read from "
                          "city names at the start of each line." if not used_model else
                          "Stops were read from city names at the start of each line.")
        if dropped:
            trip.note("Ignored places that are not in your text: " + ", ".join(dict.fromkeys(dropped)) + ".")
        schedule(stops, trip.prefs.start_date)
        for i, stop in enumerate(stops):
            stop.pop("pos", None)
            stop["index"] = i
            stop["hotels"] = {"status": "pending", "task_id": None, "notice": "", "chosen": None}
        trip.stops = stops
        await bus.emit(trip.id, "trip_planner", "Trip Planner", "document_parsed",
                       f"{len(stops)} stops found", status="completed",
                       data={"stops": [s["city"] for s in stops], "dropped": dropped,
                             "model": used_model, "chars": len(trip.text)})

    async def run(self, trip: Trip) -> None:
        try:
            await self.extract(trip)
            if not trip.stops:
                trip.error = "No cities were found in your text. List one city per line, in travel order."
                trip.state = "failed"
                await self._finish(trip, "trip_planner", trip.error, False)
                return
            trip.state = "planning"
            for stop in trip.stops:
                await bus.emit(trip.id, "trip_planner", "Trip Planner", "stop_planned",
                               f"{stop['city']}: {stop['nights']} nights from {stop['check_in']}",
                               data={k: stop[k] for k in ("index", "city", "nights", "check_in",
                                                          "check_out", "attractions")})
            trip.legs = build_legs(trip.stops, trip.prefs.origin, trip.prefs.return_home)
            if not trip.prefs.origin:
                trip.note("No home city was given, so travel starts at the first stop.")
            for leg in trip.legs:
                trip.add_agent(f"leg_{leg['index']}", f"Leg {leg['index'] + 1}: {leg['from']} → {leg['to']}",
                               "Finds real transport options for this leg", ["ixigo"])
            for stop in trip.stops:
                trip.add_agent(f"stay_{stop['index']}", f"Stay {stop['index'] + 1}: {stop['city']}",
                               "Finds stays near this city's sights", ["booking", "google_hotels"])
            trip.add_agent("budget", "Budget Agent", "Adds up the chosen options", ["sum"])
            await self._finish(trip, "trip_planner",
                               f"{len(trip.stops)} stops and {len(trip.legs)} legs planned", True,
                               stops=len(trip.stops), legs=len(trip.legs))

            trip.state = "searching"
            gate = asyncio.Semaphore(CONCURRENCY)
            # Hotel searches are the slowest, so they take the first slots.
            jobs = [self.stay_agent(trip, stop, gate) for stop in trip.stops]
            jobs += [self.leg_agent(trip, leg, gate) for leg in trip.legs]
            await asyncio.gather(*jobs)
            await self.budget(trip)
            trip.state = "ready"
            await bus.emit(trip.id, "trip_planner", "Trip Planner", "trip_ready", "Trip plan ready",
                           status="completed", data={"totals": trip.totals})
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logging.exception("trip %s failed", trip.id)
            trip.error = f"{type(exc).__name__}: {exc}"
            trip.state = "failed"
            await bus.emit(trip.id, "trip_planner", "Trip Planner", "agent_failed", trip.error, status="failed")

    async def leg_agent(self, trip: Trip, leg: dict[str, Any], gate: asyncio.Semaphore) -> None:
        aid = f"leg_{leg['index']}"
        async with gate:
            leg["status"] = "running"
            pref = trip.prefs.transport
            modes = ["flight", "train"] if pref in ("cheapest", "fastest") else [pref]
            await self._start(trip, aid, f"Searching {' and '.join(m + 's' for m in modes)} for {leg['date']}",
                              "leg_search_started", leg=leg["index"], modes=modes)

            async def on_call(call):
                await bus.emit(trip.id, aid, trip.agents[aid].name, "olostep_call",
                               f"Olostep {call.mode} {call.http_status or 'ERR'}",
                               status="completed" if call.ok else "failed", provider="Olostep",
                               data=call.model_dump(mode="json"))

            client = OlostepClient(on_call=on_call, use_cache=os.getenv("DATA_MODE") == "recorded")
            results = await asyncio.gather(*(fetch_mode(client, leg, m, trip.prefs.travellers) for m in modes))
            options = [o for found, _ in results for o in found]
            reasons = {m: why for m, (found, why) in zip(modes, results) if why}
            pick = choose_option(options, pref)
            notes = []
            if pick:
                leg["mode"] = pick["mode"]
                leg["chosen"] = pick["id"]
                if pick.get("arrive_day_offset") and any(
                        s["city"] == leg["to"] and s["check_in"] == leg["date"] for s in trip.stops):
                    notes.append(f"This train arrives {pick['arrive_day_offset']} day(s) after it leaves, "
                                 f"so the first night booked in {leg['to']} may go unused.")
                if pref == "fastest" and {o["mode"] for o in options} == {"flight", "train"}:
                    notes.append("ixigo's fare calendar has no flight durations; a flight is assumed faster "
                                 "unless a train takes under 5 hours.")
            elif len(modes) == 1:
                leg["mode"] = modes[0]
            for mode, why in reasons.items():
                notes.append(f"{mode.title()}: {why}")
            if any(o["mode"] == "train" for o in options):
                notes.append(IRCTC_NOTICE)
                trip.note(IRCTC_NOTICE)
            if any(o["mode"] == "flight" for o in options):
                trip.note(FLIGHT_NOTICE)
            leg["options"] = options
            leg["notice"] = " ".join(notes)
            leg["status"] = "done" if options else "failed"
            if not options:
                trip.note(f"No {leg['from']} → {leg['to']} option was found. Search this leg manually.")
            what = (f"{len(options)} option{'s' * (len(options) != 1)}, picked {pick['carrier'] or pick['mode']}" if pick
                    else f"No options found: {leg['notice']}")
            await self._finish(trip, aid, what, bool(options), "leg_search_completed",
                               leg=leg["index"], options=len(options), chosen=leg["chosen"])

    async def stay_agent(self, trip: Trip, stop: dict[str, Any], gate: asyncio.Semaphore) -> None:
        aid = f"stay_{stop['index']}"
        async with gate:
            stop["hotels"]["status"] = "running"
            near = f" near {', '.join(stop['attractions'][:3])}" if stop["attractions"] else ""
            await self._start(trip, aid, f"Searching stays in {stop['city']}{near}", "stay_search_started",
                              stop=stop["index"], city=stop["city"])
            try:
                found = await run_hotel_search(trip, stop)
            except Exception as exc:
                logging.warning("stay %s failed (%s)", stop["index"], type(exc).__name__)
                found = {"task_id": stop["hotels"]["task_id"], "hotels": [],
                         "notice": f"The hotel search stopped unexpectedly ({type(exc).__name__})."}
            hotels = found["hotels"]
            stop["hotels"]["task_id"] = found["task_id"]
            stop["hotels"]["notice"] = found["notice"]
            trip.hotels[stop["index"]] = {h.id: h for h in hotels}
            stop["hotels"]["chosen"] = hotels[0].id if hotels else None
            stop["hotels"]["status"] = "done" if hotels else "failed"
            if not hotels:
                trip.note(f"No stay was found in {stop['city']}. Search it separately.")
            what = f"{len(hotels)} stays shortlisted, top {hotels[0].name}" if hotels else (
                found["notice"] or "No stays found")
            await self._finish(trip, aid, what, bool(hotels), "stay_search_completed",
                               stop=stop["index"], hotels=len(hotels), task_id=found["task_id"])

    async def budget(self, trip: Trip) -> None:
        await self._start(trip, "budget", "Adding up the chosen options")
        trip.totals = compute_totals(trip)
        t = trip.totals
        if t["within_budget"] is False:
            trip.note(f"The plan is ₹{t['grand'] - trip.prefs.budget_total:,} over your ₹{trip.prefs.budget_total:,} budget.")
        message = f"Estimated total ₹{t['grand']:,}" + (" (incomplete)" if t["missing"] else "")
        await bus.emit(trip.id, "budget", "Budget Agent", "budget_checked", message, status="completed", data=t)
        await self._finish(trip, "budget", message, True, **t)


def choose_option(options: list[dict[str, Any]], pref: str) -> dict[str, Any] | None:
    if not options:
        return None
    priced = [o for o in options if o["price"]]
    if pref == "fastest":
        flights = [o for o in options if o["mode"] == "flight"]
        trains = sorted((o for o in options if o["mode"] == "train" and o["duration_min"]),
                        key=lambda o: o["duration_min"])
        if trains and (not flights or trains[0]["duration_min"] < 300):
            return trains[0]
        if flights:
            return min(flights, key=lambda o: o["price"] or 10**9)
        return options[0]
    if priced:
        # Equal route fares: the quicker train wins.
        return min(priced, key=lambda o: (o["price"], o["duration_min"] or 10**6))
    return options[0]


def compute_totals(trip: Trip) -> dict[str, Any]:
    transport = stays = 0
    missing: list[str] = []
    estimated = False
    for leg in trip.legs:
        option = next((o for o in leg["options"] if o["id"] == leg["chosen"]), None)
        if not option or not option.get("price_total"):
            missing.append(f"leg {leg['index'] + 1} ({leg['from']} → {leg['to']})")
            continue
        transport += int(option["price_total"])
        estimated = estimated or bool(option.get("estimated"))
    for stop in trip.stops:
        hotel = trip.hotels.get(stop["index"], {}).get(stop["hotels"]["chosen"] or "")
        total = hotel and (hotel.booking_total or hotel.base_price)
        if not hotel or not total or hotel.currency != "INR":
            missing.append(f"stay in {stop['city']}")
            continue
        stays += round(total)
        estimated = estimated or hotel.comparison_only or bool(hotel.missing_financials)
    grand = transport + stays
    limit = trip.prefs.budget_total
    return dict(transport=transport, stays=stays, grand=grand, estimated=estimated or bool(missing),
                within_budget=None if limit is None else grand <= limit, missing=missing)


planner = TripPlanner()
router = APIRouter(prefix="/api", tags=["trip"])


def parse_prefs(raw: str) -> TripPrefs:
    try:
        return TripPrefs.model_validate_json(raw or "{}")
    except ValidationError as exc:
        raise HTTPException(422, [{"loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]) from None


async def create_trip(prefs: TripPrefs, text: str, source: dict[str, Any]) -> Trip:
    trip = await planner.create(prefs, text, source)
    planner.start(trip)
    return trip


@router.post("/trip")
async def post_trip(prefs: str = Form(...), text: str | None = Form(None),
                    file: UploadFile | None = File(None)) -> dict[str, str]:
    parsed = parse_prefs(prefs)
    parts, source = [], {"kind": "text", "name": "", "chars": 0}
    if file is not None and file.filename:
        data = await file.read(MAX_BYTES + 1)
        try:
            kind, content = extract_text(file.filename, data)
        except DocumentError as exc:
            raise HTTPException(exc.status, str(exc)) from None
        parts.append(content)
        source = {"kind": kind, "name": file.filename[-120:], "chars": len(content)}
    if text and text.strip():
        parts.append(text.strip()[:MAX_CHARS])
    combined = "\n\n".join(parts)[:MAX_CHARS]
    if not combined.strip():
        raise HTTPException(400, "Upload a document or paste your list of places.")
    source["chars"] = len(combined)
    trip = await create_trip(parsed, combined, source)
    return {"trip_id": trip.id}


def _trip_or_404(trip_id: str) -> Trip:
    trip = planner.get(trip_id)
    if trip is None:
        raise HTTPException(404, f"unknown trip {trip_id}")
    return trip


@router.get("/trip/{trip_id}")
async def get_trip(trip_id: str) -> dict[str, Any]:
    return _trip_or_404(trip_id).snapshot()


@router.post("/trip/{trip_id}/choose")
async def choose(trip_id: str, body: ChooseRequest) -> dict[str, Any]:
    trip = _trip_or_404(trip_id)
    if body.leg is not None and body.option_id:
        if not 0 <= body.leg < len(trip.legs):
            raise HTTPException(400, "unknown leg")
        leg = trip.legs[body.leg]
        option = next((o for o in leg["options"] if o["id"] == body.option_id), None)
        if not option:
            raise HTTPException(400, "unknown option for this leg")
        leg["chosen"], leg["mode"] = option["id"], option["mode"]
    elif body.stop is not None and body.hotel_id:
        if not 0 <= body.stop < len(trip.stops):
            raise HTTPException(400, "unknown stop")
        if body.hotel_id not in trip.hotels.get(body.stop, {}):
            raise HTTPException(400, "unknown hotel for this stop")
        trip.stops[body.stop]["hotels"]["chosen"] = body.hotel_id
    else:
        raise HTTPException(400, "Send {leg, option_id} or {stop, hotel_id}.")
    if trip.state == "ready":
        trip.totals = compute_totals(trip)
        await bus.emit(trip.id, "budget", "Budget Agent", "budget_checked",
                       f"Estimated total ₹{trip.totals['grand']:,}", status="completed", data=trip.totals)
    return trip.snapshot()
