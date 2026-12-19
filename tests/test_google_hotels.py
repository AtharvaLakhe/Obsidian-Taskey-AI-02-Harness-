"""Offline tests for multi-site hotel research. All prices and pages are fixtures."""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from providers import google_hotels as gh
from schemas.models import DataMode, Requirements, VerificationResult, WorkflowState
from services.olostep import FETCHED_AT_KEY, OlostepError
from workflows.orchestrator import Orchestrator, Task

DAY = date.today() + timedelta(days=7)
REQ = Requirements(city="Nagpur", guests=2, check_in=str(DAY), check_out=str(DAY + timedelta(days=2)))
STAY = (f'<div data-default-days="{REQ.check_in},{REQ.check_out}"></div>'
        '<button aria-label="Number of travelers. Current number of travelers is 2."></button>')


def page(html):
    return {"html_content": html, FETCHED_AT_KEY: "2026-12-01T10:00:00+00:00"}


def card(i=1):
    return (f'<section>Stay {i} 5-star hotel <span aria-label="4.1 out of 5 stars from 1,321 reviews"></span>'
            f'<a aria-label="View prices for Stay {i}" href="/travel/search?qs={i}">View prices</a></section>')


def offer(provider="Agoda", dest="https://www.agoda.com/partners/partnersearch.aspx", total="₹4,850"):
    return (f'<a href="/travel/lodging/clk?pcurl={quote(dest, safe="")}"><span>{provider}</span>'
            '<span>Nightly price with taxes + fees</span><span>Stay total with taxes + fees</span>'
            f'<span>₹2,200</span><span>₹2,200</span><span>₹2,425</span><span>{total}</span>'
            '<span>Visit site</span></a>')


RESULTS = STAY + "<h1>Nagpur · 20 results</h1>" + card()
DETAIL = STAY + "<h1>Stay 1</h1>"


class ComparisonTests(unittest.IsolatedAsyncioTestCase):
    def prices(self, html):
        item = gh.candidates(RESULTS, REQ)[0]
        return gh.parse_prices(page(html), item, REQ, DataMode.LIVE)

    def test_only_named_sites_with_matching_https_hosts(self):
        bad = [
            offer(dest="https://www.agoda.com.bad.example/hotel"),
            offer(dest="https://www.agoda.com@bad.example/hotel"),
            offer(dest="http://www.agoda.com/hotel"),
            offer(dest="https://www.agoda.com:1234/hotel"),
            offer(provider="Booking.com"), offer(provider="Unknown", dest="https://unknown.example/"),
            offer().replace("lodging/clk", "aclk"), offer().replace("Nightly", "Members only Nightly"),
            offer().replace("Stay total", "Nightly total"), offer(total="$3,700"), offer(total="₹0"),
            offer().replace("<span>₹4,850</span>", ""),
        ]
        for link in bad:
            with self.subTest(link=link):
                self.assertIsNone(self.prices(DETAIL + link))

    def test_no_wrong_city_stay_property_or_arbitrary_navigation(self):
        for html in (RESULTS.replace("Nagpur", "Delhi"), RESULTS.replace("/travel/", "//bad.example/"),
                     RESULTS.replace("qs=1", "qs=1&url=https%3A%2F%2Fevil.example"),
                     RESULTS.replace(REQ.check_out, str(DAY)), RESULTS.replace("is 2.", "is 3.")):
            self.assertEqual(gh.candidates(html, REQ), [])
        for html in (DETAIL.replace("Stay 1", "Stay 2"), DETAIL.replace("is 2.", "is 1."),
                     DETAIL.replace(REQ.check_in, str(DAY - timedelta(days=1))), "<h1>Stay 1</h1>"):
            self.assertIsNone(self.prices(html + offer()))

    def test_whole_stay_prices_deduplicated_and_sorted(self):
        hotel = self.prices(DETAIL + offer() + offer(total="₹5,100") +
                            offer("Booking.com", "https://www.booking.com/searchresults.en.html", "₹4,700"))
        self.assertEqual([(r.provider, r.total) for r in hotel.site_rates], [("Booking.com", 4700), ("Agoda", 4850)])
        self.assertEqual((hotel.base_price, hotel.stars, hotel.rating, hotel.review_count), (4700, 5, 4.1, 1321))
        self.assertTrue(hotel.comparison_only)
        self.assertEqual(hotel.source_url, "https://www.google.com/travel/search?qs=1")

    async def test_limits_and_partial_failure(self):
        async def scrape(url, **kwargs):
            if "/hotels?" in url:
                return page(RESULTS + "".join(card(i) for i in range(2, 10)))
            if url.endswith("qs=1"):
                return page(DETAIL + offer())
            raise OlostepError("unavailable")

        client = AsyncMock()
        client.scrape.side_effect = scrape
        hotels, note = await gh.search(client, REQ, DataMode.RECORDED)
        self.assertEqual(client.scrape.await_count, 4)
        self.assertEqual([h.name for h in hotels], ["Stay 1"])
        self.assertIn("1 of 3", note)
        self.assertEqual(hotels[0].data_mode, DataMode.RECORDED)
        client.reset_mock()
        for change in (dict(rooms=2), dict(currency="USD"), dict(breakfast_required=True),
                       dict(free_cancellation_required=True)):
            hotels, _ = await gh.search(client, REQ.model_copy(update=change), DataMode.LIVE)
            self.assertFalse(hotels)
        client.scrape.assert_not_awaited()

    async def run_search(self, direct, comparison=True):
        task = Task("site-test", "Nagpur")
        task.data_mode = DataMode.LIVE
        task.auto_book = True

        async def scrape(url, **kwargs):
            if "www.booking.com/" in url:
                if not direct:
                    raise OlostepError("direct unavailable")
                return dict(page(""), markdown_content=(
                    "[![Stay 1](https://cf.bstatic.com/xdata/images/hotel/1.jpg)]"
                    "(https://www.booking.com/hotel/in/stay-1.en-gb.html)\n"
                    "Scored 9.1\n250 reviews\nRs. 4900\nIncludes taxes and charges\n"))
            if not comparison:
                raise OlostepError("unavailable")
            if "/hotels?" in url:
                return page(RESULTS)
            return page(DETAIL + offer() + offer("Booking.com", "https://www.booking.com/hotel", "₹5,400"))

        task.olostep.scrape = scrape
        await Orchestrator().run_understanding(task, REQ.model_copy(update=dict(budget_total=5000)))
        return task

    async def test_comparison_alone_cannot_auto_pay_or_open_checkout(self):
        task = await self.run_search(False)
        self.assertEqual(task.state, WorkflowState.WAITING_FOR_APPROVAL, task.error)
        self.assertFalse(task.checkout.get("best_offer"))
        hotel = task.recommendations["best_overall"]
        self.assertEqual(hotel.verification, VerificationResult.PARTIALLY_VERIFIED)
        self.assertEqual([r.total for r in hotel.site_rates], [4850])
        with self.assertRaisesRegex(ValueError, "Google Hotels"):
            await Orchestrator().approve(task, hotel.id)

    async def test_direct_listing_preserves_terms_when_grouped_or_comparison_fails(self):
        for comparison in (True, False):
            task = await self.run_search(True, comparison)
            # Auto-book now hands a direct top pick to real checkout (main._then_autobook);
            # the pipeline itself always ends waiting for approval.
            self.assertEqual(task.state, WorkflowState.WAITING_FOR_APPROVAL, task.error)
            self.assertFalse(task.recommendations["best_overall"].comparison_only)
            self.assertEqual(len(task.hotels), 1)
            hotel = task.hotels[0]
            self.assertFalse(hotel.comparison_only)
            self.assertEqual(hotel.booking_total, 4900)
            self.assertEqual(len(hotel.site_rates), int(comparison))
