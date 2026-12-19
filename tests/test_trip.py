"""Trip planner tests. No model, Olostep or provider requests."""
import asyncio
import io
import json
import sys
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from schemas.models import Hotel  # noqa: E402
from services.documents import DocumentError, extract_text  # noqa: E402
from services.events import bus  # noqa: E402
from workflows import trip as trip_mod  # noqa: E402
from workflows.trip import (TripPrefs, build_legs, choose_option, fallback_stops,  # noqa: E402
                            ground_stops, resolve_airport, schedule, stated_nights)

START = date.today() + timedelta(days=40)
DOC = """My Rajasthan list
1. Jaipur - 3 nights. Amber Fort, Hawa Mahal
2. Udaipur: City Palace and Lake Pichola
"""


def make_pdf(lines):
    body = " T* ".join(f"({line}) Tj" for line in lines)
    content = f"BT /F1 12 Tf 14 TL 72 720 Td {body} ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
            b"/Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1)
    out += b"".join(b"%010d 00000 n \n" % off for off in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    return out


def make_docx(lines):
    import docx
    document = docx.Document()
    for line in lines:
        document.add_paragraph(line)
    table = document.add_table(rows=1, cols=2)
    table.rows[0].cells[0].text, table.rows[0].cells[1].text = "Udaipur", "2 nights"
    buf = io.BytesIO()
    document.save(buf)
    return buf.getvalue()


def prefs(**kw):
    return TripPrefs(**({"origin": "Mumbai", "start_date": START, "travellers": 2,
                         "transport": "cheapest", "default_nights": 2, "return_home": True} | kw))


def hotel(key, total):
    return Hotel(id=key, name=f"Hotel {key}", provider="Booking.com",
                 source_url=f"https://www.booking.com/hotel/in/{key}.html",
                 retrieved_at=datetime.now(timezone.utc), currency="INR",
                 base_price=total, booking_total=total, effective_total=total)


def option(leg, mode, price, minutes=None, k=0):
    return dict(id=f"leg{leg}-{mode}-{k}", mode=mode, provider="ixigo", carrier="Carrier", depart=None,
                arrive=None, duration_min=minutes, price=price, price_total=price * 2 if price else None,
                currency="INR", book_url="https://www.ixigo.com/x", bookable=True, estimated=True)


class DocumentTests(unittest.TestCase):
    def test_txt_and_md(self):
        self.assertEqual(extract_text("list.txt", DOC.encode("utf-8-sig")), ("txt", DOC.strip()))
        kind, text = extract_text("Plan.MD", b"# Trip\n\n- Jaipur\r\n- Udaipur\n")
        self.assertEqual(kind, "md")
        self.assertIn("- Jaipur\n- Udaipur", text)

    def test_pdf(self):
        kind, text = extract_text("europe.pdf", make_pdf(["Jaipur 3 nights", "Udaipur"]))
        self.assertEqual(kind, "pdf")
        self.assertIn("Jaipur 3 nights", text)
        self.assertIn("Udaipur", text)

    def test_docx(self):
        kind, text = extract_text("trip.docx", make_docx(["Jaipur - Amber Fort"]))
        self.assertEqual(kind, "docx")
        self.assertIn("Jaipur - Amber Fort", text)
        self.assertIn("Udaipur | 2 nights", text)

    def test_expansion_and_page_limits(self):
        with patch("services.documents.MAX_DOCX_EXPANDED", 32, create=True):
            with self.assertRaises(DocumentError) as error:
                extract_text("trip.docx", make_docx(["Jaipur"]))
            self.assertEqual(error.exception.status, 413)
        with patch("services.documents.MAX_PDF_PAGES", 0, create=True):
            with self.assertRaises(DocumentError) as error:
                extract_text("trip.pdf", make_pdf(["Jaipur"]))
            self.assertEqual(error.exception.status, 413)

    def test_rejections(self):
        for name, data, status in [("a.exe", b"MZ", 415), ("a.txt", b"x" * (2 * 1024 * 1024 + 1), 413),
                                   ("a.txt", b"", 400), ("a.pdf", b"not a pdf", 400),
                                   ("a.docx", b"PK\x03\x04junk", 400), ("a.txt", b"  \n ", 400)]:
            with self.assertRaises(DocumentError) as ctx:
                extract_text(name, data)
            self.assertEqual(ctx.exception.status, status, name)


class PlanningTests(unittest.TestCase):
    def test_document_order_and_invented_places(self):
        raw = [{"city": "Udaipur", "attractions": ["City Palace", "Sajjangarh"]},
               {"city": "Paris", "attractions": ["Eiffel Tower"]},
               {"city": "Jaipur", "nights": 5, "attractions": ["Amber Fort", "hawa mahal", "Nahargarh"]},
               {"city": "Jaipur"}, {"city": "Mumbai"}, "junk", {"city": ""}]
        stops, dropped = ground_stops(raw, DOC, prefs())
        self.assertEqual([s["city"] for s in stops], ["Jaipur", "Udaipur"])
        self.assertEqual(stops[0]["attractions"], ["Amber Fort", "hawa mahal"])
        self.assertEqual(stops[1]["attractions"], ["City Palace"])
        for name in ("Paris", "Sajjangarh", "Nahargarh"):
            self.assertIn(name, dropped)
        # The model said 5; the text says 3 next to Jaipur.
        self.assertEqual([s["nights"] for s in stops], [3, 2])
        self.assertEqual([s["nights_stated"] for s in stops], [True, False])

    def test_stated_nights(self):
        text = "3 nights in Jaipur, then two nights Udaipur. Goa for a while"
        self.assertEqual(stated_nights(text, "Jaipur", None), 3)
        self.assertEqual(stated_nights(text, "Udaipur", 4), 2)
        self.assertIsNone(stated_nights(text, "Goa", None))
        self.assertIsNone(stated_nights(text, "Goa", 9))

    def test_dates_and_legs(self):
        stops = [{"city": "Jaipur", "nights": 3}, {"city": "Udaipur", "nights": 2}]
        schedule(stops, date(2027, 2, 26))
        self.assertEqual([(s["check_in"], s["check_out"]) for s in stops],
                         [("2027-02-26", "2027-03-01"), ("2027-03-01", "2027-03-03")])
        legs = build_legs(stops, "Mumbai", True)
        self.assertEqual([(l["from"], l["to"], l["date"]) for l in legs],
                         [("Mumbai", "Jaipur", "2027-02-26"), ("Jaipur", "Udaipur", "2027-03-01"),
                          ("Udaipur", "Mumbai", "2027-03-03")])
        self.assertEqual(len(build_legs(stops, "Mumbai", False)), 2)
        self.assertEqual([(l["from"], l["to"]) for l in build_legs(stops, "", True)], [("Jaipur", "Udaipur")])
        self.assertEqual([l["index"] for l in legs], [0, 1, 2])

    def test_fallback_reads_only_known_cities(self):
        found = fallback_stops("- Jaipur: 3 nights\n2 nights in Udaipur\nBuy sunscreen\nMumbai → Goa")
        self.assertEqual([f["city"] for f in found], ["Jaipur", "Udaipur", "Mumbai", "Goa"])

    def test_choice_and_airports(self):
        flight, train = option(0, "flight", 4500), option(0, "train", 900, minutes=600)
        self.assertIs(choose_option([flight, train], "cheapest"), train)
        self.assertIs(choose_option([flight, train], "fastest"), flight)
        self.assertIs(choose_option([flight, option(0, "train", 900, minutes=200)], "fastest")["mode"], "train")
        self.assertIsNone(choose_option([], "cheapest"))
        self.assertEqual(resolve_airport("Goa"), "GOI")
        self.assertEqual(resolve_airport("Jaipur"), "JAI")

    def test_prefs_validation(self):
        with self.assertRaises(ValueError):
            prefs(start_date=date.today() - timedelta(days=1))
        with self.assertRaises(ValueError):
            prefs(transport="boat")


class TripApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = FastAPI()
        app.include_router(trip_mod.router)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        self.addAsyncCleanup(self.client.aclose)
        self.model = AsyncMock(return_value={"stops": [
            {"city": "Jaipur", "attractions": ["Amber Fort", "Hawa Mahal"]},
            {"city": "Udaipur", "nights": 2, "attractions": ["Lake Pichola"]},
            {"city": "Atlantis"}]})
        self.enterContext(patch.object(trip_mod.runtime, "structured", self.model))
        self.running = 0
        self.peak = 0

        async def fake_leg(client, leg, mode, people):
            self.running += 1
            self.peak = max(self.peak, self.running)
            await asyncio.sleep(0.02)
            self.running -= 1
            if leg["to"] == "Udaipur":
                return [], "Olostep could not load the ixigo page. Try again later."
            if mode == "flight":
                return [option(leg["index"], "flight", 4000)], ""
            return [option(leg["index"], "train", 800, minutes=700)], ""

        async def fake_stay(trip, stop):
            await asyncio.sleep(0.02)
            if stop["city"] == "Udaipur":
                return {"task_id": "t-u", "hotels": [], "notice": "No readable stays for these dates."}
            return {"task_id": "t-j", "hotels": [hotel("a", 9000), hotel("b", 12000)], "notice": ""}

        self.enterContext(patch.object(trip_mod, "fetch_mode", fake_leg))
        self.enterContext(patch.object(trip_mod, "run_hotel_search", fake_stay))

    async def wait_ready(self, trip_id):
        trip = trip_mod.planner.get(trip_id)
        await asyncio.wait_for(trip.worker, 5)
        return (await self.client.get(f"/api/trip/{trip_id}")).json()

    async def test_partial_failure_still_completes(self):
        body = {"prefs": json.dumps({"origin": "Mumbai", "start_date": START.isoformat(), "travellers": 2,
                                     "transport": "cheapest", "default_nights": 4, "budget_total": 20000,
                                     "return_home": True})}
        res = await self.client.post("/api/trip", data=body,
                                     files={"file": ("plan.txt", b"Jaipur: Amber Fort, Hawa Mahal\n"
                                                                 b"Udaipur 2 nights - Lake Pichola\n", "text/plain")})
        self.assertEqual(res.status_code, 200, res.text)
        trip_id = res.json()["trip_id"]
        self.assertTrue(trip_id.startswith("tr_"))
        snap = await self.wait_ready(trip_id)

        self.assertEqual(snap["state"], "ready")
        self.assertEqual(snap["source"]["kind"], "txt")
        self.assertEqual([s["city"] for s in snap["stops"]], ["Jaipur", "Udaipur"])
        self.assertEqual([s["nights"] for s in snap["stops"]], [4, 2])
        self.assertEqual(snap["stops"][0]["check_in"], START.isoformat())
        self.assertEqual(snap["stops"][1]["check_out"], (START + timedelta(days=6)).isoformat())
        self.assertIn("Atlantis", " ".join(snap["notices"]))

        legs = snap["legs"]
        self.assertEqual([(l["from"], l["to"], l["status"]) for l in legs],
                         [("Mumbai", "Jaipur", "done"), ("Jaipur", "Udaipur", "failed"), ("Udaipur", "Mumbai", "done")])
        self.assertEqual(legs[0]["mode"], "train")
        self.assertEqual(legs[0]["chosen"], "leg0-train-0")
        self.assertEqual(legs[1]["options"], [])
        self.assertIn("Olostep", legs[1]["notice"])
        self.assertIn("IRCTC", legs[0]["notice"])

        stays = [s["hotels"] for s in snap["stops"]]
        self.assertEqual([s["status"] for s in stays], ["done", "failed"])
        self.assertEqual(stays[0]["chosen"], "a")
        self.assertEqual(stays[1]["top"], [])
        self.assertIn("No readable stays", stays[1]["notice"])

        totals = snap["totals"]
        self.assertEqual((totals["transport"], totals["stays"], totals["grand"]), (3200, 9000, 12200))
        self.assertTrue(totals["estimated"])
        self.assertTrue(totals["within_budget"])
        self.assertEqual(len(totals["missing"]), 2)

        ids = [a["id"] for a in snap["agents"]]
        self.assertEqual(ids, ["trip_planner", "leg_0", "leg_1", "leg_2", "stay_0", "stay_1", "budget"])
        self.assertEqual({a["id"]: a["status"] for a in snap["agents"]}["leg_1"], "failed")
        self.assertGreater(self.peak, 1, "legs should run concurrently")
        events = [e.event_type for e in bus.history(trip_id)]
        for name in ("trip_created", "document_parsed", "stop_planned", "leg_search_started",
                     "leg_search_completed", "stay_search_started", "stay_search_completed",
                     "budget_checked", "trip_ready"):
            self.assertIn(name, events)

        res = await self.client.post(f"/api/trip/{trip_id}/choose", json={"leg": 0, "option_id": "leg0-flight-0"})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()["legs"][0]["mode"], "flight")
        res = await self.client.post(f"/api/trip/{trip_id}/choose", json={"stop": 0, "hotel_id": "b"})
        self.assertEqual(res.json()["totals"]["grand"], 8000 + 1600 + 12000)
        for bad in ({"leg": 0, "option_id": "nope"}, {"stop": 0, "hotel_id": "zzz"}, {"leg": 9, "option_id": "x"}, {}):
            self.assertEqual((await self.client.post(f"/api/trip/{trip_id}/choose", json=bad)).status_code, 400)

    async def test_model_down_uses_line_fallback(self):
        self.model.side_effect = RuntimeError("AgentRuntime not initialized")
        res = await self.client.post("/api/trip", data={
            "text": "Jaipur\nUdaipur\n", "prefs": json.dumps({"start_date": START.isoformat(), "transport": "train"})})
        snap = await self.wait_ready(res.json()["trip_id"])
        self.assertEqual([s["city"] for s in snap["stops"]], ["Jaipur", "Udaipur"])
        self.assertEqual([(l["from"], l["to"]) for l in snap["legs"]], [("Jaipur", "Udaipur")])
        self.assertTrue(any("model was unavailable" in n for n in snap["notices"]))

    async def test_no_places_fails_honestly(self):
        self.model.return_value = {"stops": [{"city": "Paris"}]}
        res = await self.client.post("/api/trip", data={
            "text": "Pack light and buy sunscreen", "prefs": json.dumps({"start_date": START.isoformat()})})
        snap = await self.wait_ready(res.json()["trip_id"])
        self.assertEqual(snap["state"], "failed")
        self.assertEqual(snap["stops"], [])
        self.assertIn("No cities", snap["error"])

    async def test_request_validation(self):
        ok = json.dumps({"start_date": START.isoformat()})
        cases = [({"prefs": ok}, None, 400),
                 ({"prefs": json.dumps({"start_date": "2001-01-01"}), "text": "Jaipur"}, None, 422),
                 ({"prefs": "not json", "text": "Jaipur"}, None, 422),
                 ({"prefs": ok}, {"file": ("x.exe", b"MZ", "application/octet-stream")}, 415)]
        for data, files, status in cases:
            res = await self.client.post("/api/trip", data=data, files=files)
            self.assertEqual(res.status_code, status, res.text)
        self.assertEqual((await self.client.get("/api/trip/tr_missing")).status_code, 404)


if __name__ == "__main__":
    unittest.main()
