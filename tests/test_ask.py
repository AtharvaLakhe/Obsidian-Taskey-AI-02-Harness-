"""Ask Taskey router tests. No model or provider requests."""
import asyncio
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from providers.travel import Search  # noqa: E402
from services import ask as ask_mod  # noqa: E402
from services.ask import decide, parse_budget, parse_dates, parse_route, parse_travellers  # noqa: E402
from workflows import trip as trip_mod  # noqa: E402

TODAY = date(2026, 12, 19)
DAY = date.today() + timedelta(days=30)
SPOKEN = f"{DAY.day} {DAY:%B %Y}"


class ParsingTests(unittest.TestCase):
    def test_dates(self):
        cases = {
            "on 2027-03-10": [date(2027, 3, 10)],
            "10th March": [date(2027, 3, 10)],
            "Dec 25": [date(2026, 12, 25)],
            "from 5 to 8 Jan 2027": [date(2027, 1, 5), date(2027, 1, 8)],
            "March 3-6": [date(2027, 3, 3), date(2027, 3, 6)],
            "on 12/01/2027": [date(2027, 1, 12)],
            "tomorrow": [date(2026, 12, 20)],
            "next friday": [date(2026, 12, 25)],
            "in two weeks": [date(2027, 1, 2)],
            "in three weeks": [date(2027, 1, 9)],
            "in a month": [date(2027, 1, 19)],
            "in 5 days": [date(2026, 12, 24)],
            "in a week": [date(2026, 12, 26)],
            "next month": [date(2027, 1, 19)],
            "in eleven days": [date(2026, 12, 30)],
            "31 February": [],
            "I may travel with 2 adults for 3 nights": [],
        }
        for text, expected in cases.items():
            self.assertEqual(parse_dates(text, TODAY), expected, text)
        # Month arithmetic clamps to the last day of a shorter month.
        self.assertEqual(parse_dates("in a month", date(2027, 1, 31)), [date(2027, 2, 28)])

    def test_budget(self):
        self.assertEqual(parse_budget("under ₹5,000"), 5000)
        self.assertEqual(parse_budget("Train to Pune, budget of Rs 1200"), 1200)
        self.assertEqual(parse_budget("INR 20000"), 20000)
        self.assertIsNone(parse_budget("hotel in Jaipur for 2 nights"))

    def test_route_and_people(self):
        self.assertEqual(parse_route("flight from Mumbai to New Delhi on 10 March"), ("Mumbai", "New Delhi"))
        self.assertEqual(parse_route("train to Jaipur from Delhi tomorrow"), ("Delhi", "Jaipur"))
        self.assertEqual(parse_route("hotel in Goa for 2 adults"), ("", "Goa"))
        self.assertEqual(parse_travellers("for 3 adults"), 3)
        self.assertEqual(parse_travellers("two people"), 2)
        self.assertEqual(parse_travellers("me and my wife"), 2)
        self.assertIsNone(parse_travellers("for 12 adults"))

    def test_decide(self):
        self.assertEqual(decide("Plan a Rajasthan itinerary", None, []), "trip")
        self.assertEqual(decide("Delhi then Agra", "hotel", ["Delhi", "Agra"]), "trip")
        self.assertEqual(decide("cheap flight to Goa", "hotel", []), "flight")
        self.assertEqual(decide("IRCTC ticket to Pune", None, []), "train")
        self.assertEqual(decide("hotel in Jaipur for 2 nights", "flight", []), "hotel")
        self.assertEqual(decide("book a dinner table", "hotel", []), "unsupported")
        self.assertEqual(decide("what is the weather", None, []), "unsupported")


class AskApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = FastAPI()
        app.include_router(ask_mod.router)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        self.addAsyncCleanup(self.client.aclose)
        self.model = AsyncMock(return_value={})
        self.enterContext(patch.object(ask_mod.runtime, "structured", self.model))

    async def post(self, text):
        res = await self.client.post("/api/ask", json={"text": text})
        self.assertEqual(res.status_code, 200, res.text)
        return res.json()

    async def test_flight_is_a_valid_search(self):
        self.model.return_value = {"route": "flight", "origin": "Mumbai", "destination": "Narnia"}
        out = await self.post(f"Need a flight from Mumbai to Delhi on {SPOKEN} for 2 adults")
        self.assertEqual(out["route"], "flight")
        search = Search.model_validate(out["search"])
        self.assertEqual((search.category, search.origin, search.destination, search.day, search.people),
                         ("Flights", "Mumbai", "Delhi", DAY, 2))

    async def test_example_searches_with_relative_dates_and_budget(self):
        self.model.return_value = {"route": "flight", "origin": "Delhi", "destination": "Zurich"}
        out = await self.post("Flight from Delhi to Zurich in two weeks for 2 adults under ₹5,000")
        self.assertEqual(out["route"], "flight")
        search = Search.model_validate(out["search"])
        self.assertEqual((search.day, search.people, search.budget_total),
                         (date.today() + timedelta(days=14), 2, 5000))
        self.model.return_value = {"route": "train", "origin": "Mumbai", "destination": "Goa"}
        out = await self.post("Train from Mumbai to Goa in three weeks, under ₹1,200")
        search = Search.model_validate(out["search"])
        self.assertEqual((search.category, search.day, search.budget_total),
                         ("Trains", date.today() + timedelta(days=21), 1200))
        self.model.return_value = {"route": "trip", "origin": "Delhi",
                                  "destinations": ["Paris", "Amsterdam", "Berlin"]}
        with patch.object(trip_mod.planner, "start") as start:
            out = await self.post("Trip from Delhi to Paris, Amsterdam and Berlin, 3 nights each, "
                                  "starting in a month, under ₹2,00,000")
        self.assertEqual(out["route"], "trip")
        self.assertIsNotNone(out["trip_id"], out)
        start.assert_called_once()
        prefs = trip_mod.planner.get(out["trip_id"]).prefs
        self.assertEqual((prefs.start_date, prefs.budget_total),
                         (ask_mod._add_months(date.today(), 1), 200000))

    async def test_train_without_date_asks_for_it(self):
        self.model.side_effect = RuntimeError("Ollama is not running")
        out = await self.post("train from Delhi to Jaipur")
        self.assertEqual(out["route"], "train")
        self.assertEqual(out["missing"], ["day"])
        self.assertEqual(out["search"]["category"], "Trains")
        self.assertIn("travel date", out["message"])
        self.assertFalse(out["model"])

    async def test_model_places_must_be_in_text(self):
        self.model.return_value = {"route": "train", "origin": "Pune", "destination": "Agra"}
        out = await self.post(f"a train on {SPOKEN}")
        self.assertEqual(out["search"]["origin"], "")
        self.assertEqual(set(out["missing"]), {"origin", "destination"})

    async def test_hotel_creates_task(self):
        from workflows.orchestrator import orchestrator
        create = AsyncMock(return_value=SimpleNamespace(id="abc123", worker=None))
        with patch.object(orchestrator, "create_task", create), \
                patch.object(orchestrator, "run_understanding", AsyncMock()) as run:
            out = await self.post("Hotel in Jaipur near Amber Fort, 2 nights from 10 March")
            await asyncio.gather(*ask_mod._jobs)
        self.assertEqual((out["route"], out["task_id"]), ("hotel", "abc123"))
        create.assert_awaited_once()
        run.assert_called_once()

    async def test_trip_creates_trip(self):
        self.model.return_value = {"route": "trip", "origin": "Mumbai", "destinations": ["Jaipur", "Udaipur", "Rome"]}
        with patch.object(trip_mod.planner, "start") as start:
            out = await self.post(f"From Mumbai: Jaipur then Udaipur by train, starting {SPOKEN}, 3 nights each, 2 people")
        self.assertEqual(out["route"], "trip")
        trip = trip_mod.planner.get(out["trip_id"])
        start.assert_called_once_with(trip)
        p = trip.prefs
        self.assertEqual((p.origin, p.start_date, p.transport, p.default_nights, p.travellers, p.return_home),
                         ("Mumbai", DAY, "train", 3, 2, True))

    async def test_trip_without_date(self):
        out = await self.post("Plan a tour of Kerala")
        self.assertEqual((out["route"], out["trip_id"], out["missing"]), ("trip", None, ["start_date"]))

    async def test_unsupported(self):
        out = await self.post("Book me a dinner table for four")
        self.assertEqual(out["route"], "unsupported")
        self.assertIn("hotels, flights, trains", out["message"])
        self.assertEqual((await self.client.post("/api/ask", json={"text": ""})).status_code, 422)


if __name__ == "__main__":
    unittest.main()
