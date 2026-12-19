"""Visible-Chromium checkout preparation.

Every navigation, click and fill is submitted to CheckoutGuard first. The browser
driver has no independent authority: if the guard does not return ALLOW, nothing
happens. The terminal success state is CHECKOUT_READY, reached by *stopping*.

Uses an isolated browser profile (spec section 7) so nothing touches the user's real
Chrome session, cookies or logins.
"""
from __future__ import annotations

import math
import re
from datetime import datetime, timezone
from paths import CACHE, DESKTOP
from typing import Any, Awaitable, Callable
from urllib.parse import parse_qs, urlsplit

from automation.checkout_guard import CheckoutGuard, CheckoutStage, Decision
from providers import booking
from schemas.models import Hotel, Requirements

SHOTS_DIR = CACHE / "shots"

# Synthetic traveller - spec section 25 requires synthetic profiles for testing.
# MOCK: demonstration traveller, never a real identity.
DEMO_TRAVELLER = {
    "firstName": "Alex",
    "lastName": "Demo",
    "email": "alex.demo@example.invalid",
}

Emit = Callable[[str, str, dict[str, Any]], Awaitable[None]]


class CheckoutPreparer:
    def __init__(self, hotel: Hotel, req: Requirements, emit: Emit) -> None:
        self.hotel = hotel
        self.req = req
        self.emit = emit
        self.guard = CheckoutGuard(hotel.provider)
        self.screenshots: list[str] = []
        self.steps: list[dict[str, Any]] = []
        self.quoted_price: float | None = None
        self.price_changed = False
        self.final_url: str | None = None

    def _record(self, action: str, verdict: Any, detail: str = "") -> None:
        self.steps.append({
            "action": action,
            "decision": verdict.decision.value,
            "reason": verdict.reason,
            "stage": verdict.stage.value,
            "detail": detail,
            "at": datetime.now(timezone.utc).isoformat(),
        })

    async def run(self, headless: bool = False) -> dict[str, Any]:
        """Open the real listing, walk permitted steps, stop at the boundary."""
        try:
            from playwright.async_api import async_playwright
        except ImportError as exc:
            return self._result(error=f"Playwright unavailable: {exc}")

        SHOTS_DIR.mkdir(parents=True, exist_ok=True)

        target_url = (
            booking.listing_url(self.hotel.source_url, self.req)
            if self.hotel.provider == booking.PROVIDER
            else self.hotel.source_url
        )

        if not self._matches_listing(target_url):
            return self._result(stopped_reason="Unsupported provider, listing or travel dates",
                                needs_manual=True)

        async with async_playwright() as pw:
            # Deliberately NO automation-masking flags (e.g. disabling the
            # AutomationControlled blink feature). Spec section 8 forbids evading
            # anti-automation measures. The browser identifies as what it is.
            context = await pw.chromium.launch_persistent_context(
                user_data_dir="",  # temporary, isolated per checkout
                headless=headless,
                channel="msedge" if DESKTOP else None,
                viewport={"width": 1440, "height": 900},
                locale="en-GB",
            )
            page = context.pages[0] if context.pages else await context.new_page()
            page.set_default_timeout(40_000)

            try:
                await self.emit("browser_opened",
                                f"Opened isolated Chromium for {self.hotel.provider}",
                                {"provider": self.hotel.provider, "headless": headless})

                # CP16 - open the real selected listing, with the traveller's dates.
                verdict = self.guard.evaluate_navigation(CheckoutStage.LISTING, url=target_url)
                self._record("navigate:listing", verdict, target_url)
                if not verdict.allowed:
                    return self._result(stopped_reason=verdict.reason, needs_manual=True)

                await self._load(page, target_url)
                # Booking.com's JS check redirects to ?chal_t=..., which replaces the
                # query string and silently drops the dates - and a dateless listing
                # shows no stay price. Once the check has passed, its cookie is set, so
                # loading the dated URL again goes straight through. One retry, the
                # same as a visitor pressing reload.
                if "checkin=" in target_url and "checkin=" not in page.url:
                    await self.emit("checkout_preparation_started",
                                    "Provider dropped the travel dates - reloading with them",
                                    {"url": page.url})
                    await self._load(page, target_url)
                if not self._matches_listing(page.url):
                    return self._result(stopped_reason="Listing or trip details changed during navigation",
                                        needs_manual=True)
                self.final_url = page.url
                await self._shot(page, "listing")

                body = await self._text(page)
                scan = self.guard.evaluate_page(body, url=page.url)
                self._record("scan:listing", scan, f"{len(body)} chars visible")

                if scan.decision is Decision.BLOCK:
                    # Unreadable page: a challenge, a block, or a failed load. Hand
                    # control to the human rather than act blind or claim success.
                    await self.emit("task_paused",
                                    "Provider page did not render readable content - "
                                    "manual takeover required",
                                    {"url": page.url, "reason": scan.reason})
                    return self._result(stopped_reason=scan.reason, needs_manual=True)

                await self.emit("checkout_preparation_started",
                                f"Opened {self.hotel.name} on {self.hotel.provider}",
                                {"url": page.url})

                # Freezing on ambiguous text is safe, but does not prove readiness.
                if scan.decision != Decision.STOP_BOUNDARY or not scan.matched:
                    self.guard.freeze("no commitment control identified")
                    return self._result(stopped_reason="No commitment control identified",
                                        needs_manual=True)
                controls = page.locator("button, a, [role=button], input[type=submit]")
                labels = await controls.evaluate_all(
                    "els => els.filter(e => e.getClientRects().length && "
                    "getComputedStyle(e).visibility === 'visible')"
                    ".map(e => e.innerText || e.value || e.getAttribute('aria-label') || '')"
                )
                if (not self._matches_listing(page.url)
                        or not self.guard.confirm_visible_control(labels)):
                    return self._result(stopped_reason="Could not confirm a visible commitment control",
                                        needs_manual=True)
                await self.emit("commitment_boundary_detected", scan.reason,
                                {"matched": scan.matched, "url": page.url,
                                 "stage": self.guard.stage.value})
                await self._revalidate_price(body)
                await self._shot(page, "boundary")
                if self.quoted_price is None:
                    return self._result(stopped_reason="Could not identify a single stay total",
                                        needs_manual=True)
                return self._result(stopped_reason=scan.reason)
            except Exception as exc:
                return self._result(error=f"{type(exc).__name__}: {exc}")
            finally:
                await context.close()

    def _matches_listing(self, url: str) -> bool:
        """Only the supported provider's dated, original listing can be reviewed."""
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
        """Never choose the closest number from a page of unrelated rates."""
        if self.hotel.currency != "INR" or not self.hotel.base_price:
            return
        # Require a labelled total. Nightly rates, crossed-out prices and unrelated
        # amounts must not establish the quote. Multiple totals need human review.
        amounts = re.findall(
            r"(?im)^\s*(?:total(?: price| for (?:the )?stay)?|stay total|price for (\d+) nights?)"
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
        await self.emit("price_extracted", f"Provider stay total: INR {self.quoted_price:,.2f}",
                        {"expected": self.hotel.base_price, "current": self.quoted_price,
                         "changed": self.price_changed})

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

    @staticmethod
    async def _text(page: Any) -> str:
        try:
            return await page.inner_text("body")
        except Exception:
            return ""

    async def _shot(self, page: Any, label: str) -> None:
        path = SHOTS_DIR / f"{self.hotel.id}-{label}.png"
        try:
            await page.screenshot(path=str(path), full_page=False)
            self.screenshots.append(path.name)
        except Exception:
            pass

    def _result(self, *, error: str | None = None, stopped_reason: str = "",
                needs_manual: bool = False) -> dict[str, Any]:
        # The guard is the single source of truth for whether a boundary was reached.
        return {
            "hotel_id": self.hotel.id,
            "hotel_name": self.hotel.name,
            "provider": self.hotel.provider,
            "source_url": self.hotel.source_url,
            "final_url": self.final_url,
            "quoted_price": self.quoted_price,
            "recommended_price": self.hotel.base_price,
            "price_changed": self.price_changed,
            "currency": self.hotel.currency,
            "guard": self.guard.state(),
            "steps": self.steps,
            "screenshots": self.screenshots,
            "boundary_reached": self.guard.boundary_reached,
            "needs_manual_takeover": needs_manual,
            "stopped_reason": stopped_reason,
            "error": error,
            "payment_submitted": False,
            "reservation_created": False,
            "prepared_at": datetime.now(timezone.utc).isoformat(),
            "traveller": DEMO_TRAVELLER,
        }
