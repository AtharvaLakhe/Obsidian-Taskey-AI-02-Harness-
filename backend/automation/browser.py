"""Real checkout in a visible browser, up to the provider's payment page.

Every navigation, click and fill is submitted to CheckoutGuard first. The driver has
no independent authority: if the guard does not return ALLOW, nothing happens.

Taskey 1.2.0: the success state is AT_PAYMENT - the provider's own payment step is
open with the traveller's details filled in, nothing typed into payment fields and
nothing submitted. The window is left open so the traveller pays there themselves.

Uses an isolated, temporary browser profile so nothing touches the user's own
browser session, cookies or logins. No automation-masking flags: the browser
identifies as what it is, and captchas, OTPs and logins are handed to the user.
"""
from __future__ import annotations

import asyncio
import math
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs, urlsplit

from automation.checkout_guard import CheckoutGuard, CheckoutStage, Decision
from services.credentials import child_env
from paths import CACHE, DESKTOP
from providers import booking
from schemas.models import Hotel, Requirements

SHOTS_DIR = CACHE / "shots"

Emit = Callable[[str, str, dict[str, Any]], Awaitable[None]]

ROOM_TABLE_SUBMIT = "button.hp_rt_input, button.js-reservation-button"
DETAILS_URL = re.compile(r"^https://secure\.booking\.com/book\.html")
HUMAN_CHECK = re.compile(
    r"(?i)verify (?:that )?you(?:'re| are) (?:a )?human|are you a robot|captcha|"
    r"press (?:and|&) hold|unusual traffic|enter the (?:code|otp)|one[- ]time password"
)
CONTROL_LABELS = (
    "els => els.filter(e => e.getClientRects().length && "
    "getComputedStyle(e).visibility === 'visible')"
    ".map(e => (e.innerText || e.value || e.getAttribute('aria-label') || '').trim())"
)


# ---------------------------------------------------------------------------
# Browser sessions that outlive a single request
# ---------------------------------------------------------------------------

@dataclass
class BrowserSession:
    id: str
    context: Any
    page: Any
    closed: bool = False


class SessionRegistry:
    """Keeps checkout windows open after automation stops, so the traveller can pay
    in them. Closed on emergency stop, when the user closes the window, or on exit."""

    def __init__(self) -> None:
        self._pw: Any = None
        self._lock = asyncio.Lock()
        self.sessions: dict[str, BrowserSession] = {}

    async def open(self, session_id: str, headless: bool) -> BrowserSession:
        from playwright.async_api import async_playwright

        async with self._lock:
            if self._pw is None:
                self._pw = await async_playwright().start()
        context = await self._pw.chromium.launch_persistent_context(
            user_data_dir="",  # temporary and isolated, deleted when closed
            headless=headless, env=child_env(),
            channel="msedge" if DESKTOP else None,
            viewport={"width": 1440, "height": 900},
            locale="en-GB",
        )
        page = context.pages[0] if context.pages else await context.new_page()
        page.set_default_timeout(40_000)
        session = BrowserSession(session_id, context, page)
        context.on("close", lambda *_: setattr(session, "closed", True))
        self.sessions[session_id] = session
        return session

    async def close(self, session_id: str) -> None:
        session = self.sessions.pop(session_id, None)
        if session and not session.closed:
            session.closed = True
            try:
                await session.context.close()
            except Exception:
                pass

    async def close_all(self) -> None:
        for session_id in list(self.sessions):
            await self.close(session_id)
        if self._pw is not None:
            try:
                await self._pw.stop()
            except Exception:
                pass
            self._pw = None


sessions = SessionRegistry()


# ---------------------------------------------------------------------------
# Shared step recording
# ---------------------------------------------------------------------------

class _Recorder:
    guard: CheckoutGuard
    emit: Emit

    def _init_record(self, checkout_id: str | None) -> None:
        self.checkout_id = checkout_id or "co_" + uuid.uuid4().hex[:8]
        self.screenshots: list[str] = []
        self.steps: list[dict[str, Any]] = []
        self.filled_fields: list[str] = []
        self.final_url: str | None = None
        self.state = "running"
        self.message = ""

    def _record(self, action: str, verdict: Any, detail: str = "") -> None:
        self.steps.append({
            "action": action,
            "decision": verdict.decision.value,
            "reason": verdict.reason,
            "stage": verdict.stage.value,
            "detail": detail,
            "at": datetime.now(timezone.utc).isoformat(),
        })

    async def _step(self, message: str, **data: Any) -> None:
        await self.emit("checkout_step", message, {"checkout_id": self.checkout_id, **data})

    async def _shot(self, page: Any, label: str) -> None:
        SHOTS_DIR.mkdir(parents=True, exist_ok=True)
        path = SHOTS_DIR / f"{self.checkout_id}-{label}.png"
        try:
            await page.screenshot(path=str(path), full_page=False)
            self.screenshots.append(path.name)
        except Exception:
            pass

    @staticmethod
    async def _text(page: Any) -> str:
        try:
            return await page.inner_text("body")
        except Exception:
            return ""

    @staticmethod
    async def _load(page: Any, url: str) -> None:
        """Navigate and let the page settle the way any visitor's browser would.
        Providers often run a JS check before rendering; we wait for it, we do not
        solve, skip or spoof it."""
        await page.goto(url, wait_until="domcontentloaded")
        try:
            await page.wait_for_load_state("networkidle", timeout=20_000)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# Hotel checkout - Booking.com playbook
# ---------------------------------------------------------------------------

class CheckoutPreparer(_Recorder):
    """Booking.com: listing -> room -> guest details (filled) -> payment page (stop)."""

    def __init__(self, hotel: Hotel, req: Requirements, emit: Emit,
                 profile: Any = None, checkout_id: str | None = None) -> None:
        self.hotel = hotel
        self.req = req
        self.emit = emit
        self.profile = profile
        self.guard = CheckoutGuard(hotel.provider)
        self.quoted_price: float | None = None
        self.price_changed = False
        self._init_record(checkout_id)

    async def run(self, headless: bool = False) -> dict[str, Any]:
        try:
            import playwright.async_api  # noqa: F401
        except ImportError as exc:
            return self._result(error=f"Playwright unavailable: {exc}")

        target_url = (
            booking.listing_url(self.hotel.source_url, self.req)
            if self.hotel.provider == booking.PROVIDER
            else self.hotel.source_url
        )
        if not self._matches_listing(target_url):
            return self._result(needs_user="Taskey can only complete checkout for direct "
                                           "Booking.com listings with your exact dates. "
                                           "Open the provider to continue.")
        if self.profile is None:
            return self._result(needs_user="Add your traveller details in Settings first.")

        keep_open = True
        try:
            session = await sessions.open(self.checkout_id, headless)
            page = session.page
            await self.emit("browser_opened", f"Opened a private browser window for {self.hotel.provider}",
                            {"provider": self.hotel.provider, "checkout_id": self.checkout_id})

            # 1. The real listing, with the traveller's dates.
            verdict = self.guard.evaluate_navigation(CheckoutStage.LISTING, url=target_url)
            self._record("navigate:listing", verdict, target_url)
            if not verdict.allowed:
                return self._result(needs_user=verdict.reason)
            await self._load(page, target_url)
            # Booking.com's JS check can redirect to ?chal_t=..., dropping the dates.
            # Once passed, its cookie is set; one reload, as any visitor would.
            if "checkin=" in target_url and "checkin=" not in page.url:
                await self._step("Booking.com dropped the travel dates - reloading with them")
                await self._load(page, target_url)
            if not self._matches_listing(page.url):
                return self._result(needs_user="Booking.com changed the listing or dates during "
                                               "loading. Check the window before continuing.")
            self.final_url = page.url
            body = await self._text(page)
            if HUMAN_CHECK.search(body):
                return self._result(needs_user="Booking.com is asking you to prove you're human. "
                                               "Complete it in the window.")
            readable = self.guard.evaluate_readable(body)
            self._record("scan:listing", readable, f"{len(body)} chars visible")
            if not readable.allowed:
                return self._result(needs_user="The Booking.com page did not load properly. "
                                               "Continue in the window.")
            await self._shot(page, "listing")
            await self._step(f"Opened {self.hotel.name} on Booking.com")

            # 2. Choose the room and press the room table's own submit.
            verdict = self.guard.evaluate_navigation(CheckoutStage.ROOM_SELECT, url=page.url)
            self._record("navigate:room_select", verdict)
            if not verdict.allowed:
                return self._result(needs_user=verdict.reason)
            chosen = await self._choose_room(page)
            if not chosen:
                return self._result(needs_user="Booking.com shows no bookable room for these "
                                               "dates. Pick one in the window.")
            await self._step(f"Selected {self.req.rooms} room: {chosen}")
            button = page.locator(ROOM_TABLE_SUBMIT).first
            label = (await button.inner_text()) if await button.count() else ""
            verdict = self.guard.evaluate_control("room_table_submit", label)
            self._record("click:room_table_submit", verdict, label)
            if not verdict.allowed:
                return self._result(needs_user="Booking.com's reserve button has changed. "
                                               "Taskey stopped rather than guess.")
            await button.scroll_into_view_if_needed()
            await button.click()
            try:
                await page.wait_for_url(DETAILS_URL, timeout=40_000)
            except Exception:
                return self._result(needs_user="Booking.com did not open the guest details step. "
                                               "Continue in the window.")
            await self._settle(page)

            # 3. Guest details from the traveller profile.
            verdict = self.guard.evaluate_navigation(CheckoutStage.GUEST_DETAILS, url=page.url)
            self._record("navigate:guest_details", verdict, page.url.split("?")[0])
            if not verdict.allowed:
                return self._result(needs_user=verdict.reason)
            self.final_url = page.url
            body = await self._text(page)
            if HUMAN_CHECK.search(body):
                return self._result(needs_user="Booking.com is asking you to prove you're human. "
                                               "Complete it in the window.")
            await self._fill_details(page)
            await self._revalidate_price(body)
            await self._shot(page, "details")
            await self._step(f"Filled {len(self.filled_fields)} guest details",
                             fields=self.filled_fields)

            button = page.get_by_role("button", name=re.compile(r"next:?\s*final details", re.I)).first
            label = (await button.inner_text()) if await button.count() else ""
            verdict = self.guard.evaluate_control("details_submit", label)
            self._record("click:details_submit", verdict, label)
            if not verdict.allowed:
                return self._result(needs_user="Your details are filled in. Booking.com's next "
                                               "button has changed, so Taskey stopped - "
                                               "continue in the window.")
            await button.click()
            await self._settle(page, wait_ms=2500)

            # 4. The payment step: confirm on evidence, then stop and touch nothing.
            self.final_url = page.url
            verdict = self.guard.evaluate_navigation(CheckoutStage.PAYMENT, url=page.url)
            self._record("navigate:payment", verdict, page.url.split("?")[0])
            body = await self._text(page)
            labels = await page.locator("button, a, [role=button], input[type=submit]").evaluate_all(
                CONTROL_LABELS)
            arrived = self.guard.arrive_payment(body, page.url, labels, await self._has_card_fields(page))
            self._record("confirm:payment_page", arrived)
            if arrived.decision is not Decision.STOP_BOUNDARY:
                return self._result(needs_user="Booking.com did not move to payment - it may need a "
                                               "detail Taskey could not fill. Check the highlighted "
                                               "fields in the window.")
            await self._revalidate_price(body)
            await self._shot(page, "payment")
            return self._result(at_payment=True)
        except asyncio.CancelledError:
            keep_open = False
            raise
        except Exception as exc:
            keep_open = False
            return self._result(error=f"{type(exc).__name__}: {exc}")
        finally:
            if not keep_open or self.guard.emergency_stopped:
                await sessions.close(self.checkout_id)

    # -- steps -------------------------------------------------------------

    @staticmethod
    async def _settle(page: Any, wait_ms: int = 0) -> None:
        try:
            await page.wait_for_load_state("networkidle", timeout=20_000)
        except Exception:
            pass
        if wait_ms:
            await page.wait_for_timeout(wait_ms)

    async def _choose_room(self, page: Any) -> str | None:
        """Prefer the room type the search recommended; otherwise the first offered."""
        selects = page.locator('select[name^="nr_rooms_"]')
        count = await selects.count()
        if not count:
            return None
        wanted = (self.hotel.room_type or "").strip().lower()
        chosen_index = 0
        if wanted:
            for i in range(count):
                row = selects.nth(i).locator("xpath=ancestor::tr[1]")
                try:
                    if wanted in (await row.inner_text()).lower():
                        chosen_index = i
                        break
                except Exception:
                    continue
        select = selects.nth(chosen_index)
        values = await select.evaluate("e => [...e.options].map(o => o.value)")
        want = str(self.req.rooms or 1)
        if want not in values:
            return None
        await select.select_option(want)
        try:
            name = await select.locator("xpath=ancestor::tr[1]").locator(
                ".hprt-roomtype-icon-link, .hprt-roomtype-link, a").first.inner_text()
        except Exception:
            name = self.hotel.room_type or "room"
        return re.sub(r"\s+", " ", name).strip() or "room"

    def _profile_value(self, name: str, auto: str) -> str | None:
        p = self.profile
        token = re.sub(r"[^a-z0-9]", "", (name or "").lower())
        by_auto = {
            "given-name": p.first_name, "family-name": p.last_name,
            "name": f"{p.first_name} {p.last_name}", "email": p.email,
            "tel-national": p.phone, "tel": p.phone_country_code + p.phone,
            "tel-country-code": p.phone_country_code, "country": p.nationality,
            "sex": p.gender, "bday": p.date_of_birth,
        }
        by_name = {
            "firstname": p.first_name, "lastname": p.last_name, "email": p.email,
            "emailconfirm": p.email, "phone": p.phone, "phonenumber": p.phone,
            "mobile": p.phone, "mobilenumber": p.phone, "countrycode": p.phone_country_code,
        }
        return by_auto.get(auto) or by_name.get(token)

    async def _fill_details(self, page: Any) -> None:
        fields = page.locator("form input:visible, form select:visible")
        for i in range(await fields.count()):
            el = fields.nth(i)
            try:
                info = await el.evaluate(
                    "e => ({tag: e.tagName, type: e.type || '', name: e.name || '', "
                    "auto: (e.autocomplete || '').toLowerCase(), value: e.value || ''})")
            except Exception:
                continue
            if info["type"] in ("hidden", "checkbox", "radio", "submit", "button"):
                continue
            verdict = self.guard.evaluate_fill(info["name"], info["auto"])
            value = self._profile_value(info["name"], info["auto"])
            if not verdict.allowed or not value:
                if not verdict.allowed:
                    self._record(f"fill:{info['name'] or info['auto']}", verdict)
                continue
            try:
                if info["tag"] == "SELECT":
                    if not await self._select(el, info, value):
                        continue
                else:
                    if info["value"]:
                        continue  # never overwrite what is already there
                    await el.fill(value)
            except Exception:
                continue
            self.filled_fields.append(info["auto"] or info["name"])
            self._record(f"fill:{info['name'] or info['auto']}", verdict, "from traveller profile")

    @staticmethod
    async def _select(el: Any, info: dict[str, str], value: str) -> bool:
        options = await el.evaluate("e => [...e.options].map(o => [o.value, o.text])")
        if info["auto"] == "tel-country-code" or "countrycode" in info["name"].lower():
            pattern = re.compile(re.escape(value) + r"(?!\d)")
            match = next((v for v, t in options if pattern.search(t) or pattern.search(v)), None)
        else:
            match = next((v for v, _ in options if v.lower() == value.lower()), None)
        if match is None:
            return False
        await el.select_option(match)
        return True

    @staticmethod
    async def _has_card_fields(page: Any) -> bool:
        for frame in page.frames:
            try:
                if await frame.locator('input[autocomplete^="cc-"]').count():
                    return True
            except Exception:
                continue
            if re.search(r"(?i)payment|card", frame.url or ""):
                return True
        return False

    def _matches_listing(self, url: str) -> bool:
        """Only the supported provider's dated, original listing can be opened."""
        source, actual = urlsplit(self.hotel.source_url), urlsplit(url)
        query = parse_qs(actual.query)
        required = {
            "checkin": self.req.check_in, "checkout": self.req.check_out,
            "group_adults": self.req.guests, "no_rooms": self.req.rooms,
            "selected_currency": self.req.currency,
        }
        return (
            self.hotel.provider == booking.PROVIDER
            and actual.scheme == source.scheme == "https"
            and actual.netloc == source.netloc == "www.booking.com"
            and actual.path == source.path and actual.path.startswith("/hotel/")
            and all(value and query.get(key) == [str(value)] for key, value in required.items())
        )

    async def _revalidate_price(self, text: str) -> None:
        """Read a single labelled stay total. Never pick the closest of several numbers."""
        if self.hotel.currency != "INR" or not self.hotel.base_price:
            return
        amounts = re.findall(
            r"(?im)^\s*(?:total(?: price| for (?:the )?stay)?|stay total|price|price for (\d+) nights?)"
            r"\s*:?\s*(?:Rs\.|₹|INR)\s*(\d+(?:,\d{2,3})*(?:\.\d{1,2})?)\s*$", text
        )
        if len(amounts) != 1:
            return
        nights, amount = amounts[0]
        if nights and int(nights) != self.req.nights:
            return
        quote = float(amount.replace(",", ""))
        if not math.isfinite(quote) or quote <= 0:
            return
        self.quoted_price = quote
        self.price_changed = self.quoted_price != self.hotel.base_price
        await self.emit("price_extracted", f"Booking.com stay total: INR {self.quoted_price:,.0f}",
                        {"expected": self.hotel.base_price, "current": self.quoted_price,
                         "changed": self.price_changed, "checkout_id": self.checkout_id})

    def _result(self, *, error: str | None = None, needs_user: str = "",
                at_payment: bool = False) -> dict[str, Any]:
        if error:
            self.state, self.message = "failed", f"Checkout stopped: {error}"
        elif at_payment:
            self.state = "at_payment"
            self.message = ("Reached Booking.com's payment page with your details filled in. "
                            "Finish payment in that window - Taskey has not paid or booked.")
            if self.price_changed and self.quoted_price is not None:
                self.message += (f" Note: Booking.com now shows INR {self.quoted_price:,.0f}; "
                                 f"the search showed INR {self.hotel.base_price:,.0f}.")
        else:
            self.state, self.message = "needs_user", needs_user
        return {
            "checkout_id": self.checkout_id,
            "kind": "hotel",
            "state": self.state,
            "message": self.message,
            "hotel_id": self.hotel.id,
            "hotel_name": self.hotel.name,
            "provider": self.hotel.provider,
            "source_url": self.hotel.source_url,
            "url": self.final_url,
            "final_url": self.final_url,
            "quoted_price": self.quoted_price,
            "recommended_price": self.hotel.base_price,
            "price_changed": self.price_changed,
            "currency": self.hotel.currency,
            "filled_fields": list(self.filled_fields),
            "guard": self.guard.state(),
            "steps": self.steps,
            "screenshots": self.screenshots,
            "at_payment": self.state == "at_payment",
            "boundary_reached": self.guard.boundary_reached,
            "needs_manual_takeover": self.state == "needs_user",
            "stopped_reason": self.message,
            "error": error,
            "payment_submitted": False,
            "reservation_created": False,
            "prepared_at": datetime.now(timezone.utc).isoformat(),
        }


# ---------------------------------------------------------------------------
# Flights, trains and other providers - honest handoff
# ---------------------------------------------------------------------------

# Booking sites Taskey may open for handoff. Anything else is refused.
HANDOFF_HOSTS = {
    "www.ixigo.com", "ixigo.com", "www.irctc.co.in", "www.makemytrip.com",
    "www.google.com", "www.goindigo.in", "www.airindia.com", "www.opentable.com",
    "www.booking.com",
}

HANDOFF_NOTICE = {
    "flight": ("Opened {provider} with your route, date and travellers. Flight sites ask "
               "for an OTP login before passenger details and payment - continue in the "
               "window. Taskey has not paid or booked."),
    "train": ("Opened {provider} for this train. Indian train tickets are issued through "
              "IRCTC and need your IRCTC login with captcha/OTP - continue in the window. "
              "Taskey has not paid or booked."),
}


class HandoffPreparer(_Recorder):
    """Opens the official booking page for an option and hands it to the traveller.

    Flight and train sites require OTP or IRCTC login before passenger details, which
    Taskey must not and does not get past. So it opens the exact route/date page and
    stops - no clicks, no form fills."""

    def __init__(self, kind: str, offer: dict[str, Any], emit: Emit,
                 checkout_id: str | None = None) -> None:
        self.kind = kind
        self.offer = offer
        self.emit = emit
        self.provider = str(offer.get("provider") or "the provider")
        self.guard = CheckoutGuard(self.provider)
        self._init_record(checkout_id)

    def target(self) -> str | None:
        url = str(self.offer.get("book_url") or self.offer.get("url") or "")
        parts = urlsplit(url)
        if parts.scheme != "https" or parts.netloc not in HANDOFF_HOSTS:
            return None
        return url

    async def run(self, headless: bool = False) -> dict[str, Any]:
        url = self.target()
        if not url:
            self.state, self.message = "failed", "This option has no trusted booking link."
            return self._result()
        try:
            session = await sessions.open(self.checkout_id, headless)
            await self.emit("browser_opened", f"Opened a private browser window for {self.provider}",
                            {"provider": self.provider, "checkout_id": self.checkout_id})
            await self._load(session.page, url)
            self.final_url = session.page.url
            await self._shot(session.page, "handoff")
            self.state = "needs_user"
            self.message = HANDOFF_NOTICE.get(self.kind, "Opened {provider}. Continue in the window.") \
                .format(provider=self.provider)
            return self._result()
        except Exception as exc:
            await sessions.close(self.checkout_id)
            self.state, self.message = "failed", f"Could not open {self.provider}: {type(exc).__name__}"
            return self._result()

    def _result(self) -> dict[str, Any]:
        return {
            "checkout_id": self.checkout_id, "kind": self.kind, "state": self.state,
            "message": self.message, "provider": self.provider,
            "url": self.final_url, "final_url": self.final_url,
            "quoted_price": self.offer.get("price"), "currency": self.offer.get("currency", "INR"),
            "filled_fields": [], "steps": self.steps, "screenshots": self.screenshots,
            "at_payment": False, "boundary_reached": False,
            "needs_manual_takeover": self.state == "needs_user",
            "payment_submitted": False, "reservation_created": False,
            "prepared_at": datetime.now(timezone.utc).isoformat(),
        }
