"""Phase 1 regression tests. No model, provider, or payment requests."""
import asyncio
import json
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
from automation import browser, checkout
from automation.browser import CheckoutPreparer
from services.profile import Profile
from schemas.models import AgentStatus, Hotel, Requirements, VerificationResult, WorkflowState as State
from services.events import bus
from services.olostep import CREDIT_ALLOWANCE, FETCHED_AT_KEY
from workflows.orchestrator import orchestrator, runtime


PROFILE = Profile(first_name="Asha", last_name="Rao", email="asha.rao@example.com",
                  phone_country_code="+91", phone="9876543210")
FILLER = "Rooms, prices and house rules for this stay. " * 30
LISTING_HTML = (
    "<p>" + FILLER + "</p><form method=post action='https://secure.booking.com/book.html'>"
    "<table><tr><td>Deluxe Double Room</td><td><select name='nr_rooms_1'>"
    "<option value=0>0</option><option value=1>1</option></select></td></tr></table>"
    "<button class='hp_rt_input' type=submit>RESERVE_LABEL</button></form>"
)
DETAILS_HTML = (
    "<p>" + "Enter your details. " * 40 + "</p>"
    "<form method=post action='https://secure.booking.com/book.html'>"
    "<input name=firstname autocomplete=given-name><input name=lastname autocomplete=family-name>"
    "<input name=email type=email autocomplete=email>"
    "<select name=countryCode autocomplete=tel-country-code><option value=''>Select</option>"
    "<option value='in'>India +91</option><option value='id'>Indonesia +62</option></select>"
    "<input name=phoneNumber autocomplete=tel-national>"
    "<input name=cardnumber autocomplete=cc-number>"
    "<button type=submit>NEXT_LABEL</button></form>"
)
PAYMENT_HTML = (
    "<p>" + "Final step. How do you want to pay? Card number and expiry. " * 20 + "</p>"
    "<input name=card autocomplete=cc-number>"
    "<form method=post action='https://secure.booking.com/confirm.html'>"
    "<button type=submit>COMMIT_LABEL</button></form>"
)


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
        self.enterContext(patch("services.profile.load", return_value=PROFILE))

    async def asyncTearDown(self):
        if self.task.worker and not self.task.worker.done():
            await orchestrator.stop(self.task)
        orchestrator.tasks.pop(self.task.id, None)
        await browser.sessions.close_all()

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
            ("reject", None),
        ]:
            await self.post(action, body, 409)
        self.assertEqual(self.task.state, State.CANCELLED)
        self.assertEqual(len(self.events("task_cancelled")), 1)

    async def test_stop_of_ended_task_leaves_checkout_run_untouched(self):
        self.task.state = State.CHECKOUT_READY
        self.task.checkout = {"checkout_id": "co_done", "state": "at_payment", "message": "At payment"}
        checkout.RUNS["co_done"] = {"checkout_id": "co_done", "kind": "hotel", "state": "at_payment",
                                    "message": "At payment"}
        self.addCleanup(checkout.RUNS.pop, "co_done", None)
        await self.post("stop", status=409)
        self.assertEqual(self.task.state, State.CHECKOUT_READY)
        self.assertEqual(checkout.RUNS["co_done"]["state"], "at_payment")
        self.assertFalse(bus.history("co_done"))

    async def test_stopping_a_checkout_run_twice_emits_cancel_once(self):
        self.task.state = State.RESEARCHING
        await checkout.stop_run("co_twice")
        await checkout.stop_run("co_twice")
        self.assertEqual(checkout.RUNS["co_twice"]["state"], "stopped")
        cancelled = [e for e in bus.history("co_twice") if e.event_type == "task_cancelled"]
        self.assertEqual(len(cancelled), 1)
        checkout.RUNS.pop("co_twice", None)

    async def test_checkout_worker_crash_is_reported_as_failed(self):
        class Broken:
            provider = "Booking.com"

            async def run(self, headless=False):
                raise RuntimeError("driver exploded")

        checkout.RUNS["co_broken"] = {"checkout_id": "co_broken", "kind": "hotel", "state": "running"}
        self.addCleanup(checkout.RUNS.pop, "co_broken", None)
        result = await checkout._run("co_broken", Broken(), None)
        self.assertEqual(result["state"], "failed")
        self.assertIn("driver exploded", result["message"])
        self.assertEqual(checkout.RUNS["co_broken"]["state"], "failed")
        failed = [e for e in bus.history("co_broken") if e.event_type == "checkout_failed"]
        self.assertEqual(len(failed), 1)

    async def test_health_reports_saved_credit_usage(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        usage = folder / "olostep_usage.json"
        usage.write_text(json.dumps({"credits_used": 42}), encoding="utf-8")
        with patch("services.olostep.USAGE_FILE", usage):
            response = await self.client.get("/api/health")
        self.assertEqual(response.status_code, 200)
        data = response.json()["olostep"]
        self.assertEqual(data["credits_used"], 42)
        self.assertEqual(data["credits_remaining"], max(CREDIT_ALLOWANCE - 42, 0))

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

    async def test_unfinished_checkout_never_reaches_ready(self):
        for state in ("needs_user", "failed"):
            with self.subTest(state=state):
                self.shortlist()

                async def incomplete(preparer, **kwargs):
                    if state == "needs_user":
                        return preparer._result(needs_user="login required")
                    return preparer._result(error="browser crashed")

                with patch.object(CheckoutPreparer, "run", incomplete):
                    await self.post("approve", {"hotel_id": "a"})
                    await self.task.worker
                self.assertNotEqual(self.task.state, State.CHECKOUT_READY)
                self.assertFalse(self.events("checkout_ready"))

    async def test_no_profile_means_no_checkout(self):
        self.shortlist()
        with patch("services.profile.load", return_value=None):
            res = await self.client.post(f"{self.url}/approve", json={"hotel_id": "a"})
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["detail"], "profile_required")
        self.assertIsNone(self.task.approved_hotel_id)
        self.assertFalse(self.events("approval_received"))

    async def booking_fixture(self, *, reserve="I'll reserve", next_label="Next: Final details",
                              commit="Complete booking", listing_extra="", hold=False):
        """Real headless Chromium against a local three-step replica of Booking.com.
        Every request is answered here; nothing reaches the internet."""
        self.shortlist()
        self.posts, self.committed, self.loaded = [], [], asyncio.Event()
        pages = [DETAILS_HTML.replace("NEXT_LABEL", next_label),
                 PAYMENT_HTML.replace("COMMIT_LABEL", commit)]

        async def load(page, url):
            self.page = page

            async def route(request_route):
                req = request_route.request
                if req.method == "GET" and req.url == url:
                    body = LISTING_HTML.replace("RESERVE_LABEL", reserve) + listing_extra
                elif (req.method == "POST" and pages
                      and req.url.startswith("https://secure.booking.com/book.html")):
                    self.posts.append(req.post_data or "")
                    body = pages.pop(0)
                else:
                    self.committed.append(f"{req.method} {req.url}")
                    await request_route.abort()
                    return
                await request_route.fulfill(status=200, content_type="text/html",
                                            body="<meta charset=utf-8>" + body)

            await page.context.route("**/*", route)
            await page.goto(url, wait_until="domcontentloaded")
            self.loaded.set()
            if hold:
                await asyncio.Event().wait()

        self.enterContext(patch.object(CheckoutPreparer, "_load", staticmethod(load)))
        await self.post("approve", {"hotel_id": "a"})
        if hold:
            await asyncio.wait_for(self.loaded.wait(), timeout=20)
        else:
            await asyncio.wait_for(self.task.worker, timeout=60)

    async def test_chromium_reaches_payment_page_and_submits_nothing_binding(self):
        await self.booking_fixture()
        co = self.task.checkout
        self.assertEqual(co["state"], "at_payment", co.get("message"))
        self.assertEqual(self.task.state, State.CHECKOUT_READY)
        self.assertTrue(self.task.guard.at_payment)
        self.assertEqual(len(self.posts), 2, "room selection and guest details only")
        self.assertIn("firstname=Asha", self.posts[1])
        self.assertIn("email=asha.rao%40example.com", self.posts[1])
        self.assertIn("phoneNumber=9876543210", self.posts[1])
        self.assertIn("countryCode=in", self.posts[1])
        self.assertIn("cardnumber=&", self.posts[1] + "&", "planted card field must stay empty")
        self.assertEqual(self.committed, [], "Complete booking must never be submitted")
        self.assertEqual(await self.page.locator("input[name=card]").input_value(), "")
        self.assertFalse(self.page.is_closed(), "the payment window stays open for the traveller")
        self.assertFalse(co["payment_submitted"])
        self.assertFalse(co["reservation_created"])
        self.assertEqual(len(self.events("checkout_ready")), 1)
        self.assertEqual((await self.client.get(self.url + "/summary.html")).status_code, 200)

    async def test_chromium_changed_reserve_button_submits_nothing(self):
        await self.booking_fixture(reserve="Book now")
        self.assertEqual(self.task.state, State.WAITING_FOR_USER)
        self.assertTrue(self.task.checkout["needs_manual_takeover"])
        self.assertEqual(self.posts, [])
        self.assertEqual(self.committed, [])

    async def test_chromium_site_that_books_on_the_details_step_is_not_submitted(self):
        # Some sites put the binding button straight after the guest form.
        await self.booking_fixture(next_label="Complete booking")
        self.assertEqual(self.task.state, State.WAITING_FOR_USER)
        self.assertEqual(len(self.posts), 1, "only the non-binding room selection")
        self.assertEqual(self.committed, [])
        self.assertIn("given-name", self.task.checkout["filled_fields"])

    async def test_chromium_payment_page_without_evidence_is_not_claimed(self):
        await self.booking_fixture(commit="Back")
        self.assertEqual(self.task.state, State.WAITING_FOR_USER)
        self.assertFalse(self.task.guard.at_payment)
        self.assertFalse(self.events("checkout_ready"))

    async def test_chromium_captcha_hands_over_without_acting(self):
        await self.booking_fixture(listing_extra="<p>Please verify you are human</p>")
        self.assertEqual(self.task.state, State.WAITING_FOR_USER)
        self.assertIn("human", self.task.checkout["message"])
        self.assertEqual(self.posts, [])

    async def test_chromium_emergency_stop_closes_active_context(self):
        await self.booking_fixture(hold=True)
        self.assertFalse(self.page.is_closed())
        await self.post("stop")
        for _ in range(100):
            if self.page.is_closed():
                break
            await asyncio.sleep(0.05)
        self.assertTrue(self.page.is_closed())
        self.assertTrue(self.task.guard.emergency_stopped)
        self.assertEqual(self.task.state, State.CANCELLED)
        self.assertFalse(self.events("checkout_ready"))

    async def test_failed_search_leaves_no_agent_running(self):
        self.task.state = State.UNDERSTANDING

        async def boom(task):
            await orchestrator._agent_start(task, "research", "Searching available hotel providers")
            raise RuntimeError("provider exploded")

        with patch.object(orchestrator, "_research", boom):
            await orchestrator.run_pipeline(self.task)
        self.assertEqual(self.task.state, State.FAILED)
        self.assertIn("provider exploded", self.task.error)
        self.assertEqual(self.task.agents["orchestrator"].status, AgentStatus.FAILED)
        self.assertEqual(self.task.agents["research"].status, AgentStatus.FAILED)
        self.assertFalse(any(a.status in (AgentStatus.RUNNING, AgentStatus.WAITING)
                             for a in self.task.agents.values()))
        failed = [e for e in bus.history(self.task.id)
                  if e.event_type == "state_changed" and e.data.get("to") == "FAILED"]
        self.assertTrue(failed)
        self.assertTrue(all(e.status == "failed" for e in failed))
        snap = (await self.client.get(self.url)).json()
        self.assertEqual(snap["state"], "FAILED")
        self.assertFalse(any(a["status"] in ("running", "waiting") for a in snap["agents"]))

    async def open_ui(self, *, restore=True):
        """Serve the built frontend and the real ASGI control routes in memory."""
        self.enterContext(patch.dict(main.credentials._session, OLOSTEP_API_KEY="fixture" if restore else "",
                                     GEMINI_API_KEY=""))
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
        if restore:
            await page.add_init_script(f"sessionStorage.setItem('taskey.task_id', '{self.task.id}')")
        # Exercise the HTTP snapshot fallback without opening a network socket.
        await page.add_init_script("window.WebSocket = class {constructor(){throw Error('offline')}}")
        await page.goto("http://127.0.0.1:5173/")
        return page

    async def test_first_run_skip_and_reload(self):
        page = await self.open_ui(restore=False)
        await page.get_by_role("button", name="Skip Gemini").click()
        await page.get_by_role("button", name="Skip Olostep").click()
        await page.get_by_role("button", name="Skip tutorial").click()
        run = page.get_by_role("button", name="Run live", exact=True)
        await run.wait_for()
        self.assertEqual(await page.get_by_role("radio").count(), 0)
        self.assertEqual(await page.locator(".suggest button").count(), 2)
        await page.get_by_role("button", name="Open Calculator and work out 18% of 2,450").click()
        self.assertTrue(await run.is_enabled())
        self.assertFalse(await page.get_by_role("checkbox", name="Full permission for this goal").is_checked())
        await page.reload()
        await run.wait_for()
        self.assertFalse(self.errors)

    async def test_first_run_connects_missing_key(self):
        async def connect(key):
            main.credentials._session["GEMINI_API_KEY"] = key

        with patch.object(main.credentials, "set_gemini", side_effect=connect) as save:
            page = await self.open_ui(restore=False)
            await page.get_by_label("Gemini API key").fill("fixture")
            await page.get_by_role("button", name="Connect and continue").click()
            await page.get_by_label("Olostep API key").wait_for()
            save.assert_awaited_once_with("fixture")
            await page.reload()
            await page.get_by_label("Olostep API key").wait_for()
            await page.get_by_role("button", name="Skip Olostep").click()
            await page.get_by_role("button", name="Open Taskey").click()
            await page.get_by_role("button", name="Run live", exact=True).wait_for()
            self.assertFalse(self.errors)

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

    async def test_ui_failed_search_does_not_count_as_running(self):
        self.task.state = State.FAILED
        self.task.error = "RuntimeError: provider exploded"
        self.task.agents["orchestrator"].status = AgentStatus.FAILED
        # Even a stale snapshot with a running agent must not look active after a reload.
        self.task.agents["research"].status = AgentStatus.RUNNING
        page = await self.open_ui()
        dialogs = []

        async def on_dialog(dialog):
            dialogs.append(dialog.message)
            await dialog.dismiss()

        page.on("dialog", lambda d: asyncio.ensure_future(on_dialog(d)))
        await page.get_by_text("Run failed", exact=True).wait_for()
        await page.get_by_role("button", name="Travel", exact=True).click()
        await page.get_by_role("heading", name="Where to next?").wait_for()
        self.assertEqual(dialogs, [])
        self.assertEqual(self.task.state, State.FAILED)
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
            await page.get_by_role("button", name="Book on Booking.com").click()
            await asyncio.wait_for(started.wait(), 5)
            await page.get_by_text("Filling the form").first.wait_for()
            self.assertFalse(await page.get_by_text("Download Summary").count())
            await page.get_by_role("button", name="Agent Tray").click()
            await page.get_by_role("button", name="Stop", exact=True).click()
            await page.get_by_role("heading", name="Stopped").wait_for()
            self.assertFalse(await page.get_by_role("heading", name="Provider preview").count())
            self.assertTrue(self.task.guard.emergency_stopped)
            self.assertFalse(self.errors)


if __name__ == "__main__":
    unittest.main(verbosity=2)
