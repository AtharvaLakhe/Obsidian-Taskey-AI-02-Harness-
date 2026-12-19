"""Regression cases for local simulation. No external calls or user wallet access."""
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from bs4 import BeautifulSoup
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from providers.travel import Search, places, prepare_offers
from services import wallet
from schemas.models import DataMode

DAY = date.today() + timedelta(days=7)


class WalletTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        cache = patch.object(wallet, "CACHE", Path(directory.name))
        cache.start()
        self.addCleanup(cache.stop)

    def prepare(self, category, rows, html="", recorded=False, auto=True, cap=None):
        search = Search(category=category, origin="Delhi", destination="Mumbai",
                        day=DAY, people=2, auto_book=auto, budget_total=cap)
        result = dict(items=rows, recorded=recorded)
        prepare_offers(result, search, BeautifulSoup(html, "html.parser"))
        return result

    def test_exact_date_shortfall_retry_and_replay(self):
        rows = [dict(day=str(DAY + timedelta(days=1)), price=1, name="Nearby"),
                dict(day=str(DAY), price=55000, name="Exact", detail="DEL → BOM")]
        ref = self.prepare("Flights", rows)["best_offer"]
        self.assertNotIn("offer_id", rows[0])
        self.assertEqual(wallet.pay(ref)["status"], "short")
        self.assertEqual(wallet.summary(), {"balance": 100000, "history": []})
        with self.assertRaises(HTTPException):
            wallet.invoice(ref)
        wallet.add(wallet.Funds(amount=10000))
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(wallet.pay, [ref] * 3))
        self.assertEqual(len({r["paid_at"] for r in results}), 1)
        self.assertEqual(wallet.summary()["balance"], 0)
        self.assertEqual(len(wallet.summary()["history"]), 1)

    def test_no_chargeable_nearby_or_recorded_results(self):
        rows = [dict(day=str(DAY + timedelta(days=1)), price=1000, name="Nearby")]
        for recorded in (False, True):
            self.assertNotIn("best_offer", self.prepare("Flights", rows, recorded=recorded))
            self.assertNotIn("offer_id", rows[0])

    def test_rail(self):
        result = self.prepare("Trains", [dict(minutes=m, name=str(m), detail="Daily") for m in (180, 120)],
                              "<table><tr><td>SL</td><td>₹ 605</td></tr></table>")
        paid = wallet.pay(result["best_offer"])
        self.assertEqual(paid["amount"], 1210)
        self.assertIn("120", paid["name"])

    def test_dining(self):
        rows = [dict(name="A", rating=3), dict(name="<script>B</script>", rating=4)]
        result = self.prepare("Restaurants", rows)
        ref = result["best_offer"]
        self.assertEqual(wallet.pay(ref)["amount"], 1000)
        html = wallet.invoice(ref).body
        self.assertIn(b"&lt;script&gt;B", html)
        self.assertIn(b"Sample invoice", html)
        manual = self.prepare("Restaurants", [dict(name="C", rating=5)], auto=False)
        self.assertNotIn("best_offer", manual)
        with patch.object(wallet.time, "time", return_value=10**10):
            with self.assertRaises(HTTPException):
                wallet.pay(manual["items"][0]["offer_id"])

    def test_ranked_stay(self):
        req = SimpleNamespace(check_in=str(DAY), check_out=str(DAY + timedelta(days=3)),
                              guests=2, city="Delhi", budget_total=6000)
        hotels = [SimpleNamespace(id=name, name=name, score=1, booking_total=price, currency="INR",
                                  missing_financials=[]) for name, price in (("A", 7000), ("B", 5000))]
        task = SimpleNamespace(data_mode=DataMode.LIVE, stopped=False, requirements=req,
                               auto_book=True, hotels=hotels, rejected=[])
        offers = wallet.hotel_offers(task)
        self.assertNotIn("A", offers["offers"])
        self.assertEqual(wallet.pay(offers["best_offer"])["name"], "B")

    def test_prefix(self):
        self.assertEqual(places("de", False)[0]["name"], "Delhi")
        self.assertEqual(places("de", True)[0]["code"], "DEL")

    def test_group_caps(self):
        samples = [
            ("Restaurants", dict(name="A", rating=4), 1000),
            ("Trains", dict(name="B", minutes=120, detail="Daily"), 1500),
            ("Flights", dict(name="C", price=1200, day=str(DAY), detail="DEL → BOM"), 2400),
        ]
        for category, row, total in samples:
            with self.subTest(category=category):
                blocked = self.prepare(category, [dict(row)], cap=total-1)
                self.assertNotIn("best_offer", blocked)
                self.assertNotIn("offer_id", blocked["items"][0])
                self.assertEqual(blocked["items"][0]["over_by"], 1)
                allowed = self.prepare(category, [dict(row)], cap=total)
                self.assertEqual(wallet.pay(allowed["best_offer"])["amount"], total)
        self.assertEqual(wallet.summary()["balance"], 100000-4900)

    def test_hotel_cost_includes_transport(self):
        req = SimpleNamespace(check_in=str(DAY), check_out=str(DAY + timedelta(days=2)),
                              guests=2, city="Delhi", budget_total=6000)
        hotel = SimpleNamespace(id="A", name="A", score=1, booking_total=5500,
                                effective_total=6200, currency="INR", missing_financials=[])
        task = SimpleNamespace(data_mode=DataMode.LIVE, stopped=False, requirements=req,
                               auto_book=True, hotels=[hotel], rejected=[])
        self.assertIn("₹200", wallet.hotel_offers(task)["why"])
        self.assertEqual(wallet.summary()["balance"], 100000)
        req.budget_total = 6200
        paid = wallet.pay(wallet.hotel_offers(task)["best_offer"])
        self.assertEqual((paid["amount"], paid["trip_total"]), (5500, 6200))

    def test_payment_checks_budget_even_with_funds(self):
        quote = dict(amount=1200, trip_total=1300, budget_total=1250)
        wallet.issue([quote])
        with self.assertRaises(HTTPException):
            wallet.pay(quote["id"])
        self.assertEqual(wallet.summary()["history"], [])
