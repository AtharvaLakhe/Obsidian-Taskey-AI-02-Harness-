"""No requests to providers, including on a machine with a configured key."""
import os
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, patch

from bs4 import BeautifulSoup
from pydantic import ValidationError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from providers.travel import Search, airport, airports, flights, restaurants, search, sources, trains

DAY = date.today() + timedelta(days=7)


def trip(category, **kwargs):
    fields = dict(category=category, origin="Delhi", destination="Mumbai", day=DAY, people=2)
    return Search(**(fields | kwargs))


class ProviderTests(unittest.IsolatedAsyncioTestCase):
    def test_dates_and_routes(self):
        for category, invalid in [
            ("Hotels", {"until": DAY}), ("Flights", {"destination": " delhi "}),
            ("Trains", {"origin": ""}), ("Restaurants", {"time": "24:30"}),
            ("Trains", {"day": date.today() - timedelta(days=1)}),
            ("Flights", {"people": 0}),
        ]:
            with self.assertRaises(ValidationError):
                trip(category, **invalid)

    def test_flights(self):
        q = trip("Flights")
        url, links = sources(q)
        self.assertTrue(url.endswith("new-delhi-mumbai-del-bom"))
        self.assertIn(f"DEL/BOM/{DAY:%d%m%Y}//2/", links["ixigo"])
        doc = BeautifulSoup('<script id="__NEXT_DATA__">{"props":{"pageProps":{"outlookData":[{"date":"'
                            + DAY.strftime("%d%m%Y") +
                            '","fare":7000,"airline":"Sample Air"}]}}}</script>', "html.parser")
        item, = flights(doc, q, date.today())
        self.assertIn("Sample Air", item["detail"])
        self.assertIn("₹7,000", item["name"])

    def test_flights_skip_bad_items_and_unknown_airports(self):
        q = trip("Flights")
        day = DAY.strftime("%d%m%Y")
        doc = BeautifulSoup(
            '<script id="__NEXT_DATA__">{"props":{"pageProps":{"outlookData":['
            '{"date":"not-a-date","fare":7000},'
            '{"date":"' + day + '","fare":"5,200","airline":"Good Air"},'
            '{"date":"' + day + '","fare":"abc"},null,'
            '{"date":"' + day + '","fare":0}]}}}</script>', "html.parser")
        item, = flights(doc, q, date.today())
        self.assertEqual(item["price"], 5200)
        self.assertIn("Good Air", item["detail"])
        self.assertIn("₹5,200", item["name"])
        unknown = trip("Flights", destination="Narnia")
        self.assertEqual(list(flights(doc, unknown, date.today())), [])

    def test_major_multi_airport_cities_resolve(self):
        codes, _ = airports()
        for city, code in {"London": "LHR", "Paris": "CDG", "New York": "JFK",
                           "Berlin": "BER", "Tokyo": "HND"}.items():
            match = airport(city)
            self.assertIsNotNone(match, city)
            self.assertEqual(match[1], code)
            self.assertIn(code, codes)
            url, links = sources(trip("Flights", origin="Delhi", destination=city))
            self.assertIsNotNone(url, city)
            self.assertIn(f"DEL/{code}/", links["ixigo"])
        # A city name still beats a matching airport code, and unknown names give None.
        self.assertEqual(airport("Goa")[1], "GOI")
        self.assertIsNone(airport("Narnia"))

    def test_restaurants(self):
        q = trip("Restaurants", destination="Rome & Milan", cuisine="seafood", time="20:45")
        url, links = sources(q)
        self.assertIn("Rome%20%26%20Milan", url)
        self.assertIn("covers=2", links["OpenTable"])
        self.assertIn("20%3A45", links["OpenTable"])
        doc = BeautifulSoup('<div role="article"><a aria-label="A" href="javascript:alert(1)"></a></div>'
                            '<div role="article"><a aria-label="B" href="https://www.google.com/maps/place/B"></a>'
                            '<div class="W4Efsd">4.2</div></div>', "html.parser")
        item, = restaurants(doc)
        self.assertEqual(item["name"], "B")

    def test_trains(self):
        doc = BeautifulSoup("<tr>" + "".join(f"<td>{v}</td>" for v in (
            "Sample ( 12345 )", "Daily", "12:00", "18:00", "Delhi", "Mumbai", "06:00 hrs"
        )) + "</tr>", "html.parser")
        row, = trains(doc, trip("Trains"))
        self.assertIn("12345/seat-availability", row["url"])

    @patch.dict(os.environ, {"OLOSTEP_API_KEY": "", "DATA_MODE": "live"})
    @patch("providers.travel.OlostepClient.scrape", new_callable=AsyncMock)
    async def test_no_key(self, scrape):
        for category in ("Trains", "Restaurants", "Flights", "Hotels"):
            result = await search(trip(category, until=DAY + timedelta(days=3)))
            self.assertTrue(result["links"])
            self.assertFalse(result["items"])
        scrape.assert_not_called()

    @patch.dict(os.environ, {"OLOSTEP_API_KEY": "fixture", "DATA_MODE": "live"})
    @patch("providers.travel.OlostepClient.scrape", new_callable=AsyncMock)
    async def test_all_search_pages_use_olostep(self, scrape):
        scrape.return_value = {"html_content": "", "_taskey_fetched_at": DAY.isoformat()}
        for category in ("Trains", "Restaurants", "Flights"):
            result = await search(trip(category))
            self.assertTrue(result["notice"])
        self.assertEqual(scrape.await_count, 3)
