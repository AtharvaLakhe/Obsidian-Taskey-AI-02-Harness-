"""Hotel selection tests use fictional listings and no network."""
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from providers import booking
from providers.travel import Search, airport, places
from schemas.models import DataMode, Hotel, Requirements, WorkflowState
from services import intelligence as ranking
from workflows.orchestrator import Orchestrator, Task

DAY = date.today() + timedelta(days=7)


def hotel(name, price, rating=4, stars=4, **distances):
    return Hotel(id=name, name=name, source_url=f"https://example.org/{name}", provider="Booking.com",
                 retrieved_at=datetime.now(timezone.utc), stars=stars, rating=rating, review_count=80,
                 distance_km=distances, base_price=price, booking_total=price, effective_total=price)


class HotelTests(unittest.IsolatedAsyncioTestCase):
    def test_unique_picks_preserve_rank_and_handle_small_sets(self):
        top = hotel("First", 1000, 5, city_centre=0)
        duplicate = hotel(" first ", 1500)
        other = hotel("Second", 2000)
        third = hotel("Third", 3000)
        for size in range(4):
            candidates = [top, other, third][:size]
            if candidates:
                candidates.extend([top, duplicate])
            result = ranking.pick_three(candidates)
            picks = [h.id for h in result.values() if h]
            self.assertEqual(picks, ["First", "Second", "Third"][:size])
        original = ranking.rank([top, third], ranking.OPTIMIZATION_PRESETS["cheapest"])
        scores = [h.score for h in original]
        self.assertIs(ranking.pick_three(original)["best_overall"], original[0])
        self.assertEqual([h.score for h in original], scores)

    def test_budget_rewards_quality_and_excludes_excess(self):
        req = Requirements(budget_total=5000)
        cheap = hotel("Basic", 2000, 3.1, 2)
        good = hotel("Comfort", 5000, 4.8, 5)
        pricey = hotel("Extra", 5001, 5, 5)
        eligible, rejected = ranking.apply_hard_constraints([cheap, good, pricey], req)
        self.assertEqual(rejected[0][0], pricey)
        self.assertIs(ranking.rank(eligible, req=req)[0], good)
        preferred = ranking.rank(eligible, ranking.OPTIMIZATION_PRESETS["cheapest"], req)
        self.assertIs(ranking.pick_three(preferred, req)["best_overall"], cheap)

    def test_airport_class_transfer_and_budget(self):
        req = Requirements(city="Nagpur", min_stars=4, near_airport=True, nights=3, budget_total=5000)
        nearest = hotel("Nearest", 4500, airport=1, city_centre=12)
        downtown = hotel("Downtown", 3000, airport=5, city_centre=0)
        options = [nearest, downtown, hotel("Far", 1000, airport=5.1),
                   hotel("Unlocated", 1000, city_centre=0.1),
                   hotel("Unknown class", 1200, 5, None, airport=1),
                   hotel("Three stars", 2000, 4.9, 3, airport=1),
                   hotel("Over after travel", 4900, airport=1)]
        for h in options:
            ranking.compute_finances(h, req)
        eligible, rejected = ranking.apply_hard_constraints(options, req)
        self.assertEqual(eligible, [nearest, downtown])
        self.assertEqual(nearest.transport_estimate, 190)
        self.assertEqual(len(rejected), 5)
        self.assertIs(ranking.rank(eligible, ranking.OPTIMIZATION_PRESETS["best_location"], req)[0], nearest)
        req.min_stars = 5
        self.assertFalse(ranking.apply_hard_constraints(options, req)[0])
        self.assertTrue(all(h.score is None for h in options))

    def test_property_class_and_guest_score_are_independent(self):
        req = Requirements(near_airport=True)
        md = """[![Hotel A](https://cf.bstatic.com/a)](https://www.booking.com/hotel/in/a.en-gb.html)
Scored 9.6
800 m from airport
Rs. 3,500
[![Hotel B](https://cf.bstatic.com/b)](https://www.booking.com/hotel/in/b.en-gb.html)
5 stars
Scored 7.8
1.2 miles from centre
Rs. 4,000"""
        a, b = booking.parse_search_markdown(md, req)
        self.assertIsNone(a.stars)
        self.assertEqual(b.stars, 5)
        self.assertNotIn("airport", b.distance_km)
        booking.attach_listing_details([a, b], """
          <div data-testid="property-card" data-coords="21.094,79.04">
            <a href="https://www.booking.com/hotel/in/a.en-gb.html?x=1"></a>
            <div data-testid="rating-stars" aria-label="3 stars"></div>
          </div>""")
        self.assertEqual((a.rating, a.stars, a.lat, a.distance_km["airport"]), (4.8, 3, 21.094, 0.8))
        self.assertIsNone(b.lat)

    def test_malformed_distance_text_is_ignored(self):
        md = """[![Hotel A](https://cf.bstatic.com/a)](https://www.booking.com/hotel/in/a.en-gb.html)
1.2.3 km from centre
Rs. 3,500
[![Hotel B](https://cf.bstatic.com/b)](https://www.booking.com/hotel/in/b.en-gb.html)
2.5 km from centre
Rs. 4,000"""
        a, b = booking.parse_search_markdown(md, Requirements())
        self.assertEqual(a.distance_km, {})
        self.assertEqual(b.distance_km, {"city_centre": 2.5})

    def test_structured_search_and_city(self):
        fields = dict(category="Hotels", destination="Nagpur", people=2, day=DAY,
                      until=DAY + timedelta(days=1), near_airport=True)
        req = Search(**fields, min_stars=4).stay()
        self.assertEqual(req.min_stars, 4)
        self.assertIn("Nagpur%20Airport", booking.search_url(req))
        self.assertEqual(airport("Nagpur")[1], "NAG")
        self.assertEqual(places("nagp", False)[0]["name"], "Nagpur")
        for invalid in [0, 6, 4.5, True]:
            with self.assertRaises(ValidationError):
                Search(**fields, min_stars=invalid)

    async def test_natural_language_and_clarification(self):
        service = Orchestrator()
        task = Task("ask", "Nagpur's best 4-star hotel near airport")
        task.budget_limit = 5000
        with patch("workflows.orchestrator.runtime.structured", AsyncMock(return_value={
            "city": "NGP", "min_rating": 4, "attractions": ["Airport"]})):
            await service.run_understanding(task)
        self.assertEqual(task.state, WorkflowState.NEEDS_INFORMATION)
        self.assertEqual(task.requirements.city, "Nagpur")
        self.assertTrue(task.requirements.near_airport)
        self.assertIsNone(task.requirements.min_rating)
        self.assertEqual(task.requirements.min_stars, 4)
        with patch.object(service, "run_pipeline", AsyncMock()) as run:
            await service.apply_clarification(task, dict(check_in=DAY.isoformat(), guests=2,
                check_out=(DAY + timedelta(days=1)).isoformat(), budget_total=7000,
                min_stars=5, breakfast_required=False))
            run.assert_awaited_once()
        self.assertEqual(task.requirements.budget_total, 5000)
        self.assertEqual(task.requirements.min_stars, 5)

    def test_bad_dates_are_dropped_or_replaced(self):
        today = date.today()
        future = today + timedelta(days=10)
        past = today - timedelta(days=5)
        reconcile = Orchestrator._reconcile_dates
        # A past check-in is not accepted.
        req = Requirements(city="Nagpur", check_in=past.isoformat(), check_out=future.isoformat(), nights=2)
        reconcile(req)
        self.assertIsNone(req.check_in)
        self.assertIsNone(req.check_out)
        self.assertIn("check_in", req.missing_mandatory())
        # A check-out before check-in is not accepted either, and it never counts as one night.
        req = Requirements(city="Nagpur", check_in=future.isoformat(),
                           check_out=(future - timedelta(days=3)).isoformat())
        reconcile(req)
        self.assertEqual(req.check_in, future.isoformat())
        self.assertIsNone(req.check_out)
        self.assertIsNone(req.nights)
        self.assertIn("check_out", req.missing_mandatory())
        # With nights stated, a bad check-out is rebuilt from check-in and nights.
        req = Requirements(city="Nagpur", check_in=future.isoformat(),
                           check_out=(future - timedelta(days=3)).isoformat(), nights=4)
        reconcile(req)
        self.assertEqual(req.check_out, (future + timedelta(days=4)).isoformat())
        self.assertEqual(req.nights, 4)
        # A valid stay keeps its real length; check-in today is allowed.
        req = Requirements(city="Nagpur", check_in=today.isoformat(),
                           check_out=(today + timedelta(days=3)).isoformat())
        reconcile(req)
        self.assertEqual(req.nights, 3)
        # Nonsense text is not a date.
        req = Requirements(city="Nagpur", check_in="next Friday", check_out="soon")
        reconcile(req)
        self.assertIsNone(req.check_in)
        self.assertIsNone(req.check_out)

    async def test_past_dates_ask_the_user_and_prompt_has_todays_date(self):
        service = Orchestrator()
        today = date.today()
        future = today + timedelta(days=10)
        model = AsyncMock(return_value={
            "city": "Nagpur", "check_in": (today - timedelta(days=3)).isoformat(),
            "check_out": future.isoformat(), "guests": 2,
        })
        task = Task("dates", "hotel in Nagpur from last week")
        with patch("workflows.orchestrator.runtime.structured", model):
            await service.run_understanding(task)
        self.assertEqual(task.state, WorkflowState.NEEDS_INFORMATION)
        self.assertIsNone(task.requirements.check_in)
        self.assertIsNone(task.requirements.check_out)
        self.assertIn("check_in", task.requirements.missing_mandatory())
        system = model.await_args.kwargs["system"]
        self.assertIn(f"Today is {today.isoformat()} ({today.strftime('%A')})", system)

    async def test_no_invented_coordinates_or_approval(self):
        task = Task("recording", "near Nagpur airport")
        task.state = WorkflowState.RESEARCHING
        task.requirements = Requirements(city="Nagpur", near_airport=True)
        task.data_mode = DataMode.RECORDED
        task.hotels = [hotel("Centre", 1000, city_centre=0.1)]
        service = Orchestrator()
        with patch("workflows.orchestrator.geocode", AsyncMock()) as lookup:
            await service._analyze(task)
            lookup.assert_not_awaited()
        self.assertIsNone(task.hotels[0].lat)
        self.assertIsNone(task.recommendations["best_overall"])
        task.state = WorkflowState.WAITING_FOR_APPROVAL
        with self.assertRaises(ValueError):
            await service.approve(task, "Centre")

