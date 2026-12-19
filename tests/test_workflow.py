"""Phase 1 regression tests. No model, provider, or payment requests."""
import asyncio
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch
from urllib.parse import urlsplit

import httpx
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
if (ROOT / ".cache/playwright").is_dir():
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(ROOT / ".cache/playwright"))

import main
from automation.browser import CheckoutPreparer
from schemas.models import Hotel, Requirements, VerificationResult, WorkflowState as State
from services.events import bus
from services.olostep import FETCHED_AT_KEY
from workflows.orchestrator import orchestrator, runtime


def offer(key="a", price=12000):
    return Hotel(
        id=key, name=f"Fixture {key}", provider="Booking.com",
        source_url=f"https://www.booking.com/hotel/gb/{key}.en-gb.html",
        retrieved_at=datetime.now(timezone.utc), currency="INR", rating=4,
        base_price=price, booking_total=price, effective_total=price, score=0.7,
        verification=VerificationResult.VERIFIED,
    )


class WorkflowTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app),
                                        base_url="http://testserver")
        self.addAsyncCleanup(self.client.aclose)
        self.task = await orchestrator.create_task("local test")
        self.task.requirements = Requirements(
            city="London", check_in="2027-03-10", check_out="2027-03-15", guests=2,
            nights=5, budget_total=20000,
        )
        self.url = f"/api/task/{self.task.id}"
        self.enterContext(patch.dict(os.environ, HEADLESS_BROWSER="1"))
        cache = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("automation.browser.SHOTS_DIR", cache / "shots"))
        self.enterContext(patch("services.wallet.CACHE", cache))

    async def asyncTearDown(self):
        if self.task.worker and not self.task.worker.done():
            await orchestrator.stop(self.task)
        orchestrator.tasks.pop(self.task.id, None)

    def shortlist(self):
        self.task.state = State.WAITING_FOR_APPROVAL
        a, b = offer(), offer("b", 15000)
        self.task.hotels = [a, b]
        self.task.recommendations = {"best_overall": a, "best_value": b}
        return a, b

    async def post(self, action, payload=None, status=200):
        response = await self.client.post(f"{self.url}/{action}", json=payload)
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def events(self, name):
        return [e for e in bus.history(self.task.id) if e.event_type == name]

    async def test_pause_during_read_resumes_once_without_repeating_request(self):
        started, release = asyncio.Event(), asyncio.Event()

        async def read(*args, **kwargs):
            started.set()
            await release.wait()
            return {"markdown_content": "fixture", FETCHED_AT_KEY: datetime.now(timezone.utc).isoformat()}

        with patch.object(self.task.olostep, "scrape", side_effect=read) as scrape, \
                patch("providers.booking.parse_search_markdown", return_value=[offer()]) as parse, \
                patch("workflows.orchestrator.geocode", return_value=None):
            self.task.worker = asyncio.create_task(orchestrator.run_pipeline(self.task))
            await asyncio.wait_for(started.wait(), 2)
            self.assertEqual((await self.post("pause"))["state"], "PAUSED")
            await self.post("pause", status=409)
            release.set()
            for _ in range(4):
                await asyncio.sleep(0)
            parse.assert_not_called()
            self.assertEqual(self.task.state, State.PAUSED)
            self.assertEqual((await self.post("resume"))["state"], "RESEARCHING")
            await asyncio.wait_for(self.task.worker, 2)
            urls = [call.args[0] for call in scrape.await_args_list]
            self.assertCountEqual([urlsplit(url).hostname for url in urls], ["www.booking.com", "www.google.com"])
            parse.assert_called_once()
            self.assertEqual(self.task.state, State.WAITING_FOR_APPROVAL)
            self.assertEqual(len(self.events("task_resumed")), 1)

    async def test_stop_while_paused_is_terminal_and_idempotent(self):
        self.task.state = State.ANALYZING
        await self.post("pause")
        self.task.worker = asyncio.create_task(self.task.safe_point())
        await asyncio.sleep(0)
        await self.post("stop")
        await self.post("stop")
        self.assertTrue(self.task.worker.cancelled())
        self.assertTrue(runtime.is_cancelled(self.task.session.id))
        for action, body in [
            ("pause", None), ("resume", None), ("clarify", {"guests": 3}),
            ("preference", {"optimization": "balanced"}), ("approve", {"hotel_id": "a"}),
            ("reject", None), ("confirm-price", None),
        ]:
            await self.post(action, body, 409)
        self.assertEqual(self.task.state, State.CANCELLED)
        self.assertEqual(len(self.events("task_cancelled")), 1)

    async def test_only_safe_stages_pause_and_resume_to_same_stage(self):
        for stage in (State.RESEARCHING, State.ANALYZING, State.VERIFYING):
            self.task.state = stage
            await self.post("pause")
            self.assertEqual((await self.post("resume"))["state"], stage.value)
            await self.post("resume", status=409)
        for stage in (State.UNDERSTANDING, State.WAITING_FOR_APPROVAL, State.PREPARING_CHECKOUT,
                      State.WAITING_FOR_USER, State.CHECKOUT_READY, State.FAILED):
            self.task.state = stage
            await self.post("pause", status=409)
            self.assertEqual(self.task.state, stage)

    async def test_stop_during_intent_cancels_worker_and_prevents_research(self):
        started = asyncio.Event()

        async def blocked(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()

        with patch.object(runtime, "structured", side_effect=blocked), \
                patch.object(orchestrator, "_research") as research:
            res = await self.client.post("/api/task", json={"request": "fixture request"})
            task = orchestrator.get(res.json()["task_id"])
            await asyncio.wait_for(started.wait(), 2)
            result = await self.client.post(f"/api/task/{task.id}/stop")
            self.assertEqual(result.json()["state"], "CANCELLED")
            self.assertTrue(task.worker.cancelled())
            research.assert_not_awaited()
            self.assertFalse(self.task.stopped)
            orchestrator.tasks.pop(task.id)

    async def test_ineligible_approval_has_no_side_effects(self):
        a, b = self.shortlist()
        a.verification = VerificationResult.PARTIALLY_VERIFIED
        b.booking_total = 30000
        self.task.hotels.extend([offer("unlisted"), offer("excluded")])
        self.task.rejected = [{"hotel_id": "excluded", "reason": "hard constraint"}]
        for key in ("unknown", "excluded", "unlisted", "a", "b"):
            await self.post("approve", {"hotel_id": key}, 409)
        self.assertIsNone(self.task.approved_hotel_id)
        self.assertIsNone(self.task.worker)
        self.assertFalse(self.events("approval_received"))
        self.assertNotEqual(self.task.checkpoints[6].status, "done")

    async def test_reject_specific_then_default_persists_across_rerank(self):
        self.shortlist()
        snapshot = await self.post("reject", {"hotel_id": "b"})
        self.assertEqual([h["id"] for h in snapshot["hotels"]], ["a"])
        self.assertEqual(snapshot["state"], "WAITING_FOR_APPROVAL")
        await self.post("preference", {"optimization": "cheapest"})
        await self.post("approve", {"hotel_id": "b"}, 409)
        snapshot = await self.post("reject")
        self.assertEqual(snapshot["stats"]["eligible_properties"], 0)
        self.assertEqual(snapshot["hotels"], [])
        self.assertFalse(any(snapshot["recommendations"].values()))
        await self.post("reject", status=409)
        self.assertEqual(len(self.events("approval_rejected")), 2)

    async def test_duplicate_approval_and_late_browser_result_after_stop(self):
        self.shortlist()
        started = asyncio.Event()

        async def slow(preparer, **kwargs):
            started.set()
            try:
                await asyncio.Event().wait()
            except asyncio.CancelledError:
                # Even a driver returning a stale success must not complete CP08.
                preparer.quoted_price = preparer.hotel.base_price
                return preparer._result()

        with patch.object(CheckoutPreparer, "run", slow):
            await self.post("approve", {"hotel_id": "a"})
            await asyncio.wait_for(started.wait(), 2)
            await self.post("approve", {"hotel_id": "b"}, 409)
            await self.post("reject", status=409)
            await self.post("clarify", {"guests": 99}, 409)
            await self.post("preference", {"optimization": "balanced"}, 409)
            await self.post("stop")
        self.assertEqual(self.task.approved_hotel_id, "a")
        self.assertEqual(len(self.events("approval_received")), 1)
        self.assertTrue(self.task.guard.emergency_stopped)
        self.assertEqual(self.task.state, State.CANCELLED)
        self.assertNotEqual(self.task.checkpoints[7].status, "done")
        self.assertFalse(self.events("checkout_ready"))

    async def test_rejection_preserves_ranking_and_rechecks_replacement(self):
        a, b = self.shortlist()
        a.rating, b.rating = 1, 5
        c = offer("c", 18000)
        c.rating = 4.8
        c.verification = None
        self.task.hotels.append(c)
        await self.post("preference", {"optimization": "highest_rated"})
        snapshot = await self.post("reject", {"hotel_id": b.id})
        self.assertEqual(snapshot["recommendations"]["best_overall"]["id"], c.id)
        self.assertEqual(c.verification, VerificationResult.VERIFIED)
        self.assertEqual(snapshot["optimization"], "highest_rated")

    async def test_mismatched_listing_dates_nights_and_unlabelled_prices(self):
        a, _ = self.shortlist()
        preparer = CheckoutPreparer(a, self.task.requirements, AsyncMock())
        from providers.booking import listing_url
        url = listing_url(a.source_url, self.task.requirements)
        self.assertTrue(preparer._matches_listing(url))
        for changed in (url.replace("2027-03-10", "2027-03-09"),
                        url.replace("/a.en", "/b.en"), url.replace("booking.com", "example.invalid"),
                        url.replace("group_adults=2", "group_adults=4")):
            self.assertFalse(preparer._matches_listing(changed))
        for text in ("Nightly: INR 12,000", "Price for 1 night: INR 12,000",
                     "Total: INR 0", "Total: GBP 12,000", "INR 12,000"):
            await preparer._revalidate_price(text)
            self.assertIsNone(preparer.quoted_price)

    async def test_stop_while_search_request_is_pending(self):
        entered = asyncio.Event()

        async def waiting(*args, **kwargs):
            entered.set()
            await asyncio.Event().wait()

        with patch.object(self.task.olostep, "scrape", side_effect=waiting), \
                patch.object(orchestrator, "_analyze") as analyze:
            self.task.worker = asyncio.create_task(orchestrator.run_pipeline(self.task))
            await asyncio.wait_for(entered.wait(), 2)
            await self.post("stop")
            analyze.assert_not_awaited()
            self.assertTrue(self.task.worker.cancelled())
            self.assertFalse(self.events("approval_requested"))
            self.assertEqual(self.task.state, State.CANCELLED)

    async def test_driver_error_does_not_leave_checkout_running(self):
        self.shortlist()
        with patch.object(CheckoutPreparer, "run", side_effect=RuntimeError("launch failed")):
            await self.post("approve", {"hotel_id": "a"})
            await self.task.worker
        self.assertEqual(self.task.state, State.FAILED)
        self.assertFalse(self.events("checkout_ready"))
        self.assertEqual((await self.client.get(self.url + "/summary.html")).status_code, 409)

    async def test_invalid_quotes_or_no_boundary_never_complete_checkout(self):
        for price, boundary in [(None, True), (0, True), (-5, True), (12000, False)]:
            with self.subTest(price=price, boundary=boundary):
                self.shortlist()

                async def incomplete(preparer, **kwargs):
                    if boundary:
                        preparer.guard.evaluate_page("Reserve")
                        preparer.guard.confirm_visible_control(["Reserve"])
                    preparer.quoted_price = price
                    preparer.price_changed = True
                    return preparer._result()

                with patch.object(CheckoutPreparer, "run", incomplete):
                    await self.post("approve", {"hotel_id": "a"})
                    await self.task.worker
                self.assertEqual(self.task.state, State.WAITING_FOR_USER)
                self.assertTrue(self.task.checkout["needs_manual_takeover"])
                await self.post("confirm-price", status=409)
                self.assertFalse(self.events("checkout_ready"))

    async def test_price_confirmation_requires_genuine_change(self):
        self.shortlist()
        self.task.state = State.WAITING_FOR_USER
        self.task.approved_hotel_id = "a"
        preparer = CheckoutPreparer(self.task.hotels[0], self.task.requirements, AsyncMock())
        self.task.guard = preparer.guard
        preparer.guard.evaluate_page("Reserve")
        preparer.guard.confirm_visible_control(["Reserve"])
        preparer.quoted_price = 12000
        self.task.checkout = preparer._result()
        await self.post("confirm-price", status=409)
        self.assertFalse(self.events("checkout_ready"))

    async def browser_fixture(self, markup, *, hold=False):
        """Use real isolated Chromium with every request fulfilled locally."""
        self.shortlist()
        self.loaded = asyncio.Event()
        self.submissions = []

        async def load(page, url):
            self.page = page

            async def route(request_route):
                request = request_route.request
                if request.method != "GET" or request.url != url:
                    self.submissions.append(request.url)
                    await request_route.abort()
                else:
                    await request_route.fulfill(status=200, content_type="text/html",
                                                body="<meta charset=utf-8>" + markup)

            await page.context.route("**/*", route)
            await page.goto(url, wait_until="domcontentloaded")
            self.loaded.set()
            if hold:
                await asyncio.Event().wait()

        self.enterContext(patch.object(CheckoutPreparer, "_load", staticmethod(load)))
        await self.post("approve", {"hotel_id": "a"})
        if hold:
            await asyncio.wait_for(self.loaded.wait(), timeout=15)
        else:
            await asyncio.wait_for(self.task.worker, timeout=15)
            self.assertIsNone(self.task.error)
            self.assertTrue(self.page.is_closed())
        self.assertEqual(self.submissions, [])

    async def test_chromium_stops_at_same_price_without_submitting(self):
        await self.browser_fixture(
            "<p>Total: INR 12,000</p><form method=post><button>Reserve</button></form>"
        )
        self.assertEqual(self.task.state, State.CHECKOUT_READY)
        self.assertEqual(self.task.checkpoints[7].status, "done")
        self.assertEqual(len(self.events("checkout_ready")), 1)
        self.assertEqual((await self.client.get(self.url + "/summary.html")).status_code, 200)

    async def test_chromium_changed_price_waits_for_explicit_confirmation(self):
        await self.browser_fixture("<p>Stay total: Rs. 12,301</p><button>Reserve</button>")
        self.assertEqual(self.task.state, State.WAITING_FOR_USER)
        self.assertFalse(self.events("checkout_ready"))
        self.assertEqual(self.task.checkout["quoted_price"], 12301)
        await self.post("confirm-price")
        self.assertEqual(self.task.state, State.CHECKOUT_READY)
        await self.post("confirm-price", status=409)
        self.assertEqual(len(self.events("checkout_ready")), 1)

    async def test_chromium_ambiguous_prices_require_manual_review(self):
        await self.browser_fixture(
            "<p>Total: INR 12,000</p><p>Total: INR 13,000</p><button>Reserve</button>"
        )
        self.assertTrue(self.task.checkout["needs_manual_takeover"])
        await self.post("confirm-price", status=409)

    async def test_chromium_text_without_control_cannot_claim_readiness(self):
        await self.browser_fixture("<p>Reserve your stay</p><p>Total: INR 12,000</p>")
        self.assertEqual(self.task.state, State.WAITING_FOR_USER)
        self.assertTrue(self.task.checkout["needs_manual_takeover"])
        self.assertFalse(self.events("commitment_boundary_detected"))

    async def test_chromium_no_boundary_and_no_price_require_manual_review(self):
        await self.browser_fixture("<p>" + "Details " * 80 + "</p><p>Total: INR 12,000</p>")
        self.assertEqual(self.task.state, State.WAITING_FOR_USER)
        self.assertTrue(self.task.checkout["needs_manual_takeover"])
        self.assertFalse(self.task.guard.control_confirmed)
        await self.post("confirm-price", status=409)

    async def test_chromium_emergency_stop_closes_active_context(self):
        await self.browser_fixture("<button>Reserve</button>", hold=True)
        self.assertFalse(self.page.is_closed())
        await self.post("stop")
        self.assertTrue(self.page.is_closed())
        self.assertTrue(self.task.guard.emergency_stopped)
        self.assertEqual(self.task.state, State.CANCELLED)
        self.assertFalse(self.events("checkout_ready"))

    async def open_ui(self):
        """Serve the built frontend and the real ASGI control routes in memory."""
        self.enterContext(patch.dict(main.credentials._session, OLOSTEP_API_KEY="fixture"))
        dist = ROOT / "frontend/dist"
        if not (dist / "index.html").exists():
            self.skipTest("Run npm run build --prefix frontend for UI coverage")
        pw = await self.enterAsyncContext(async_playwright())
        browser = await pw.chromium.launch(headless=True)
        self.addAsyncCleanup(browser.close)
        page = await browser.new_page(viewport={"width": 1440, "height": 900})
        page.set_default_timeout(8000)
        self.errors = []
        page.on("pageerror", lambda e: self.errors.append(str(e)))
        self.fail_stop = False

        async def serve(route):
            req = route.request
            url = urlsplit(req.url)
            if url.hostname != "127.0.0.1":
                await route.abort()
            elif url.path.endswith("/stop") and self.fail_stop:
                await route.fulfill(status=503)
            elif url.path.startswith("/api/"):
                res = await self.client.request(req.method, url.path, content=req.post_data,
                                                headers={"content-type": "application/json"})
                await route.fulfill(status=res.status_code, body=res.content,
                                    content_type=res.headers["content-type"])
            else:
                asset = (dist / (url.path.lstrip("/") or "index.html")).resolve()
                if asset.is_relative_to(dist) and asset.is_file():
                    await route.fulfill(path=asset)
                else:
                    await route.fulfill(status=404)

        await page.route("**/*", serve)
        await page.add_init_script(f"sessionStorage.setItem('taskey.task_id', '{self.task.id}')")
        # Exercise the HTTP snapshot fallback without opening a network socket.
        await page.add_init_script("window.WebSocket = class {constructor(){throw Error('offline')}}")
        await page.goto("http://127.0.0.1:5173/")
        return page

    async def test_ui_pause_resume_failed_stop_retry_and_reload(self):
        self.task.state = State.RESEARCHING
        page = await self.open_ui()
        await page.get_by_role("button", name="Agent Tray").click()
        await page.get_by_role("button", name="Pause", exact=True).click()
        await page.get_by_role("heading", name="Paused").wait_for()
        self.assertEqual(self.task.state, State.PAUSED)
        await page.get_by_role("button", name="Resume", exact=True).click()
        await page.get_by_role("heading", name="Collecting real listings").wait_for()
        self.fail_stop = True
        stop = page.get_by_role("button", name="Stop", exact=True)
        await stop.click()
        await page.get_by_role("alert").wait_for()
        self.assertEqual(self.task.state, State.RESEARCHING)
        self.assertTrue(await stop.is_enabled())
        self.fail_stop = False
        await stop.click()
        await page.get_by_role("heading", name="Stopped").wait_for()
        await page.reload()
        await page.get_by_role("heading", name="Stopped").wait_for()
        await page.get_by_role("button", name="Start new search").click()
        await page.get_by_role("heading", name="Where to next?").wait_for()
        self.assertFalse(self.errors)

    async def test_ui_rejection_replaces_selection_and_handles_empty_list(self):
        self.shortlist()
        page = await self.open_ui()
        await page.get_by_role("button", name="Review stay").click()
        reject = page.get_by_role("button", name="Reject", exact=True)
        await reject.click()
        await page.get_by_text("Fixture b", exact=True).first.wait_for()
        await reject.click()
        await page.get_by_text("No eligible properties", exact=True).wait_for()
        self.assertEqual(len(self.events("approval_rejected")), 2)
        self.assertFalse(await page.get_by_role("button", name="Preview provider page").count())
        self.assertFalse(self.errors)

    async def test_ui_stop_during_checkout_never_shows_ready_or_summary(self):
        self.shortlist()
        started = asyncio.Event()

        async def hold(*args, **kwargs):
            started.set()
            await asyncio.Event().wait()

        with patch.object(CheckoutPreparer, "run", hold):
            page = await self.open_ui()
            await page.get_by_role("button", name="Review stay").click()
            await page.get_by_role("button", name="Preview provider page").click()
            await asyncio.wait_for(started.wait(), 2)
            await page.get_by_role("heading", name="Opening the provider page").wait_for()
            self.assertFalse(await page.get_by_text("Download Summary").count())
            await page.get_by_role("button", name="Agent Tray").click()
            await page.get_by_role("button", name="Stop", exact=True).click()
            await page.get_by_role("heading", name="Stopped").wait_for()
            self.assertFalse(await page.get_by_role("heading", name="Provider preview").count())
            self.assertTrue(self.task.guard.emergency_stopped)
            self.assertFalse(self.errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
