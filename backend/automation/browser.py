"""Visible-Chromium checkout preparation.

Every navigation, click and fill is submitted to CheckoutGuard first. The browser
driver has no independent authority: if the guard does not return ALLOW, nothing
happens. The terminal success state is CHECKOUT_READY, reached by *stopping*.

Uses an isolated browser profile (spec section 7) so nothing touches the user's real
Chrome session, cookies or logins.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Awaitable, Callable

from automation.checkout_guard import CheckoutGuard, CheckoutStage, Decision
from providers import booking
from schemas.models import Hotel, Requirements

PROFILE_DIR = Path(__file__).resolve().parents[2] / ".cache" / "browser-profile"
SHOTS_DIR = Path(__file__).resolve().parents[2] / ".cache" / "shots"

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
        PROFILE_DIR.mkdir(parents=True, exist_ok=True)

        target_url = (
            booking.listing_url(self.hotel.source_url, self.req)
            if self.hotel.provider == booking.PROVIDER
            else self.hotel.source_url
        )

        async with async_playwright() as pw:
            # Deliberately NO automation-masking flags (e.g. disabling the
            # AutomationControlled blink feature). Spec section 8 forbids evading
            # anti-automation measures. The browser identifies as what it is.
            context = await pw.chromium.launch_persistent_context(
                user_data_dir=str(PROFILE_DIR),
                headless=headless,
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
                    return self._result(stopped_reason=verdict.reason)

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

                # CP17 - revalidate against what the provider shows right now.
                await self._revalidate_price(body)

                if scan.decision is Decision.STOP_BOUNDARY:
                    # The listing itself carries a reserve/pay control (Booking.com
                    # does). Spec section 9: stop at the EARLIER commitment point.
                    await self._shot(page, "boundary")
                    await self.emit("commitment_boundary_detected",
                                    f"Stopped at commitment control: {scan.reason}",
                                    {"matched": scan.matched, "url": page.url,
                                     "stage": self.guard.stage.value})
                    return self._result(stopped_reason=scan.reason)

                verdict = self.guard.evaluate_navigation(CheckoutStage.ROOM_SELECT)
                self._record("navigate:room_select", verdict)
                if verdict.decision is Decision.STOP_BOUNDARY:
                    await self.emit("commitment_boundary_detected", verdict.reason,
                                    {"url": page.url})
                    return self._result(stopped_reason=verdict.reason)

                # Nothing committing found and no further permitted step taken: halt
                # explicitly so the guard state matches what we report.
                self.guard.freeze("controller halted after last permitted step")
                await self._shot(page, "prepared")
                await self.emit("commitment_boundary_detected",
                                "Halted at the last permitted step before booking",
                                {"stage": self.guard.stage.value, "url": page.url})
                return self._result(stopped_reason="halted at last permitted step")
            except Exception as exc:
                return self._result(error=f"{type(exc).__name__}: {exc}")
            finally:
                if not headless:
                    await asyncio.sleep(2.5)  # let the audience see the final frame
                await context.close()

    async def _revalidate_price(self, text: str) -> None:
        """Read the prices currently shown and compare with what we recommended.

        A listing page shows several prices (room types, struck-through originals),
        so a mismatch is reported as 'differs', not asserted as a price change - we
        cannot tell which room the provider is quoting without selecting one.
        """
        import re

        matches = re.findall(r"(?:Rs\.|₹|INR)\s?([\d,]{4,})", text)
        values = []
        for m in matches:
            try:
                values.append(float(m.replace(",", "")))
            except ValueError:
                continue
        if not values:
            await self.emit("price_extracted", "Could not read a price on the listing page",
                            {"found": False})
            return

        expected = self.hotel.base_price
        # Stay totals only - nightly figures and add-ons are far below a 5-night total.
        stay_values = [v for v in values if not expected or v >= expected * 0.5]
        if not stay_values:
            stay_values = values
        self.quoted_price = (
            min(stay_values, key=lambda v: abs(v - expected)) if expected else max(stay_values)
        )
        if expected and any(abs(v - expected) <= 1 for v in stay_values):
            self.quoted_price = expected
            await self.emit("price_extracted",
                            f"Price confirmed on provider page: {expected:,.0f}",
                            {"current": expected, "changed": False})
        elif expected:
            self.price_changed = True
            await self.emit("price_extracted",
                            f"Provider page shows {self.quoted_price:,.0f}; search showed "
                            f"{expected:,.0f}. May be a different room or a price change - "
                            f"your confirmation is needed",
                            {"expected": expected, "current": self.quoted_price,
                             "changed": True})
        else:
            await self.emit("price_extracted",
                            f"Provider page price: {self.quoted_price:,.0f}",
                            {"current": self.quoted_price, "changed": False})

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
