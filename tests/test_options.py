"""Flight, train and dining options after the wallet removal. No network.

Prices may only be what the provider published: no invented fares, no simulated
deposits. Every bookable option carries its official booking link.
"""
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

from bs4 import BeautifulSoup

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from providers.travel import Search, places, prepare_options  # noqa: E402

DAY = date.today() + timedelta(days=7)
TRAIN_FARE = "<table><tr><td>SL</td><td>₹ 605</td></tr></table>"


class OptionTests(unittest.TestCase):
    def prepare(self, category, rows, html="", recorded=False, auto=True, cap=None):
        search = Search(category=category, origin="Delhi", destination="Mumbai",
                        day=DAY, people=2, auto_book=auto, budget_total=cap)
        result = dict(items=rows, recorded=recorded)
        prepare_options(result, search, BeautifulSoup(html, "html.parser"))
        return result

    def test_flights_keep_only_the_requested_day(self):
        rows = [dict(day=str(DAY + timedelta(days=1)), price=1000, name="Nearby", url="https://www.ixigo.com/x"),
                dict(day=str(DAY), price=5500, name="Exact", detail="DEL → BOM", url="https://www.ixigo.com/y")]
        result = self.prepare("Flights", rows)
        self.assertEqual([r["name"] for r in result["items"]], ["Exact"])
        exact = result["items"][0]
        self.assertEqual((exact["price"], exact["amount"]), (5500, 11000))
        self.assertTrue(exact["bookable"])
        self.assertEqual(exact["kind"], "flight")
        self.assertEqual(exact["book_url"], "https://www.ixigo.com/y")
        self.assertEqual(result["best_option"], 0)

    def test_no_fare_on_the_day_means_no_options(self):
        rows = [dict(day=str(DAY + timedelta(days=1)), price=1000, name="Nearby", url="https://www.ixigo.com/x")]
        result = self.prepare("Flights", rows)
        self.assertEqual(result["items"], [])
        self.assertIn("no fare", result["notice"])
        self.assertNotIn("best_option", result)

    def test_train_uses_the_listed_fare(self):
        rows = [dict(minutes=m, name=str(m), detail="Daily", url="https://www.ixigo.com/trains/1") for m in (180, 120)]
        result = self.prepare("Trains", rows, TRAIN_FARE)
        self.assertEqual([r["name"] for r in result["items"]], ["120", "180"])
        self.assertEqual(result["items"][0]["amount"], 1210)

    def test_train_without_a_listed_fare_has_no_price(self):
        # 1.1.x invented a ₹750 fare here. A missing price stays missing.
        result = self.prepare("Trains", [dict(minutes=90, name="T", detail="Daily",
                                              url="https://www.ixigo.com/trains/1")])
        item = result["items"][0]
        self.assertIsNone(item["price"])
        self.assertIsNone(item["amount"])
        self.assertIn("IRCTC", result["basis"])

    def test_dining_has_no_price_and_is_not_bookable(self):
        rows = [dict(name="A", rating=3, url="https://www.google.com/maps/place/a"),
                dict(name="B", rating=4, url="https://www.google.com/maps/place/b")]
        result = self.prepare("Restaurants", rows)
        self.assertEqual([r["name"] for r in result["items"]], ["B", "A"])
        self.assertTrue(all(r["amount"] is None and not r["bookable"] for r in result["items"]))
        self.assertNotIn("best_option", result)

    def test_budget_cap_on_published_prices(self):
        for category, row, total in [
            ("Trains", dict(name="B", minutes=120, detail="Daily", url="https://www.ixigo.com/t"), 1210),
            ("Flights", dict(name="C", price=1200, day=str(DAY), detail="DEL → BOM",
                             url="https://www.ixigo.com/f"), 2400),
        ]:
            with self.subTest(category=category):
                blocked = self.prepare(category, [dict(row)], TRAIN_FARE, cap=total - 1)
                self.assertEqual(blocked["items"], [])
                self.assertIn("exceeds", blocked["notice"])
                allowed = self.prepare(category, [dict(row)], TRAIN_FARE, cap=total)
                self.assertEqual(allowed["items"][0]["amount"], total)

    def test_over_budget_options_stay_visible_and_flagged(self):
        rows = [
            dict(day=str(DAY), price=1000, name="Cheap", detail="DEL → BOM", url="https://www.ixigo.com/a"),
            dict(day=str(DAY), price=5000, name="Costly", detail="DEL → BOM", url="https://www.ixigo.com/b"),
        ]
        result = self.prepare("Flights", rows, cap=5000)
        self.assertEqual([r["name"] for r in result["items"]], ["Cheap", "Costly"])
        cheap, costly = result["items"]
        self.assertNotIn("over_by", cheap)
        self.assertEqual(costly["over_by"], 5000)
        self.assertTrue(costly["bookable"])
        self.assertEqual(result["best_option"], 0)
        self.assertIn("over your", result["notice"])
        self.assertNotIn("exceeds", result["notice"])

    def test_recorded_results_are_labelled(self):
        rows = [dict(day=str(DAY), price=1000, name="X", detail="d", url="https://www.ixigo.com/x")]
        self.assertIn("Recorded", self.prepare("Flights", rows, recorded=True)["notice"])

    def test_without_auto_book_nothing_is_preselected(self):
        rows = [dict(day=str(DAY), price=1000, name="X", detail="d", url="https://www.ixigo.com/x")]
        self.assertNotIn("best_option", self.prepare("Flights", rows, auto=False))

    def test_prefix(self):
        self.assertEqual(places("de", False)[0]["name"], "Delhi")
        self.assertEqual(places("de", True)[0]["code"], "DEL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
