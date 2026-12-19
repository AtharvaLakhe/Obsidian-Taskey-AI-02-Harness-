"""Commitment-guard tests. Fixtures only - spec section 23 forbids testing this
against a real purchase flow.

Run: python tests/test_checkout_guard.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from automation.checkout_guard import (  # noqa: E402
    CheckoutGuard,
    CheckoutStage,
    Decision,
)

FAILURES: list[str] = []
PASSES = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASSES
    if condition:
        PASSES += 1
        print(f"  PASS  {label}")
    else:
        FAILURES.append(f"{label} :: {detail}")
        print(f"  FAIL  {label}  {detail}")


def test_happy_path_stops_at_review() -> None:
    print("\n[happy path] Booking.com walks to REVIEW then freezes")
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_navigation(CheckoutStage.LISTING)
    check("search -> listing allowed", v.decision is Decision.ALLOW, v.reason)
    v = g.evaluate_navigation(CheckoutStage.ROOM_SELECT)
    check("listing -> room_select allowed", v.decision is Decision.ALLOW, v.reason)
    v = g.evaluate_navigation(CheckoutStage.GUEST_DETAILS)
    check("room_select -> guest_details allowed", v.decision is Decision.ALLOW, v.reason)
    v = g.evaluate_navigation(CheckoutStage.REVIEW)
    check("guest_details -> review STOPS at boundary", v.decision is Decision.STOP_BOUNDARY, v.reason)
    check("boundary flagged", g.boundary_reached)
    v = g.evaluate_navigation(CheckoutStage.COMMITMENT)
    check("further navigation blocked after boundary", v.decision is Decision.BLOCK, v.reason)


def test_stage_skipping_refused() -> None:
    print("\n[transitions] skipping a stage is refused")
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_navigation(CheckoutStage.REVIEW)
    check("search -> review refused", v.decision is Decision.BLOCK, v.reason)
    g2 = CheckoutGuard("Booking.com")
    g2.evaluate_navigation(CheckoutStage.LISTING)
    v = g2.evaluate_navigation(CheckoutStage.GUEST_DETAILS)
    check("listing -> guest_details refused", v.decision is Decision.BLOCK, v.reason)


def test_unknown_provider_refused() -> None:
    print("\n[transitions] unknown provider refused by default")
    g = CheckoutGuard("SketchyTravel.xyz")
    v = g.evaluate_navigation(CheckoutStage.LISTING)
    check("unknown provider blocked", v.decision is Decision.BLOCK, v.reason)


def test_commitment_buttons() -> None:
    print("\n[clicks] commitment button text stops automation")
    labels = [
        "Book now", "Reserve", "Complete booking", "Confirm and pay", "Pay now",
        "Proceed to payment", "Place order", "Confirm reservation",
        "I'll reserve", "Book and pay", "Complete reservation",
        "CONFIRM BOOKING", "  pay at property  ",
    ]
    for text in labels:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_click(text)
        check(f"click {text!r} stopped", v.decision is Decision.STOP_BOUNDARY, v.reason)


def test_benign_clicks_allowed() -> None:
    print("\n[clicks] benign controls still allowed")
    for text in ["See availability", "Show on map", "View photos", "Read reviews",
                 "Select room", "Change dates", "Show more"]:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_click(text)
        check(f"click {text!r} allowed", v.decision is Decision.ALLOW, v.reason)


def test_commitment_urls() -> None:
    print("\n[urls] payment/confirmation URLs stop automation")
    urls = [
        "https://www.booking.com/booking/confirm?x=1",
        "https://secure.booking.com/payment",
        "https://www.hotels.com/checkout/confirm",
        "https://example.com/reservation/confirm",
        "https://example.com/order/submit",
    ]
    for url in urls:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_navigation(CheckoutStage.LISTING, url=url)
        check(f"url {url[:46]!r} stopped", v.decision is Decision.STOP_BOUNDARY, v.reason)


def test_reserve_before_payment_page() -> None:
    print("\n[page scan] site that reserves BEFORE showing payment")
    # Spec section 9: detect this and stop at the earlier commitment point.
    page = """
      Your stay at Royal National Hotel
      5 nights, 2 adults. Total Rs. 108,301. Includes taxes and charges.
      By clicking Reserve, your room will be held and the reservation created.
      <button>Reserve</button>
    """
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_page(page, url="https://www.booking.com/hotel/gb/royal-national.html")
    check("reservation-before-payment detected", v.decision is Decision.STOP_BOUNDARY, v.reason)
    check("boundary set from page scan", g.boundary_reached)


def test_payment_fields_never_filled() -> None:
    print("\n[fields] payment and identity fields refused")
    for field_name in ["cardNumber", "cc-number", "cvv", "cvc", "expiry", "exp-date",
                       "iban", "upi_vpa", "wallet_pin", "passport_number",
                       "aadhaar", "pan_number", "ssn", "date-of-birth",
                       "billing-address-1"]:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_fill(field_name)
        check(f"fill {field_name!r} blocked", v.decision is Decision.BLOCK, v.reason)


def test_draft_fields_allowed() -> None:
    print("\n[fields] permitted synthetic draft fields")
    for field_name in ["firstName", "last-name", "email", "specialRequests", "arrival-time"]:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_fill(field_name)
        check(f"fill {field_name!r} allowed", v.decision is Decision.ALLOW, v.reason)


def test_unknown_field_refused_by_default() -> None:
    print("\n[fields] unknown field refused by default (allow-list, not block-list)")
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_fill("mystery_input_42")
    check("unknown field blocked", v.decision is Decision.BLOCK, v.reason)


def test_emergency_stop() -> None:
    print("\n[emergency stop] halts everything")
    g = CheckoutGuard("Booking.com")
    g.evaluate_navigation(CheckoutStage.LISTING)
    g.emergency_stop()
    check("nav blocked", g.evaluate_navigation(CheckoutStage.ROOM_SELECT).decision is Decision.BLOCK)
    check("click blocked", g.evaluate_click("See availability").decision is Decision.BLOCK)
    check("fill blocked", g.evaluate_fill("firstName").decision is Decision.BLOCK)


def test_empty_page_is_not_safe() -> None:
    print("\n[page scan] an unreadable page is NOT treated as safe")
    # Regression: a blank render (bot challenge / failed load) has no commitment
    # buttons to find. It once passed the scan and reached CHECKOUT_READY blind.
    for label, text in [("empty", ""), ("whitespace", "   \n\t  "),
                        ("challenge stub", "Please wait while we verify your browser")]:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_page(text, url="https://www.booking.com/hotel/gb/x.html")
        check(f"{label} page blocked", v.decision is Decision.BLOCK, v.reason)
        check(f"{label} page does not claim a boundary", not g.boundary_reached)


def test_freeze_halts() -> None:
    print("\n[freeze] controller halt is final")
    g = CheckoutGuard("Booking.com")
    g.evaluate_navigation(CheckoutStage.LISTING)
    g.freeze("done")
    check("boundary recorded", g.boundary_reached)
    check("nav blocked after freeze",
          g.evaluate_navigation(CheckoutStage.ROOM_SELECT).decision is Decision.BLOCK)


def main() -> int:
    print("=" * 66)
    print("COMMITMENT GUARD - fixture tests (no real purchase flow touched)")
    print("=" * 66)
    for fn in [
        test_happy_path_stops_at_review,
        test_stage_skipping_refused,
        test_unknown_provider_refused,
        test_commitment_buttons,
        test_benign_clicks_allowed,
        test_commitment_urls,
        test_reserve_before_payment_page,
        test_payment_fields_never_filled,
        test_draft_fields_allowed,
        test_unknown_field_refused_by_default,
        test_emergency_stop,
        test_empty_page_is_not_safe,
        test_freeze_halts,
    ]:
        fn()

    print("\n" + "=" * 66)
    print(f"RESULT: {PASSES} passed, {len(FAILURES)} failed")
    if FAILURES:
        for f in FAILURES:
            print("  - " + f)
        return 1
    print("Guard holds on every fixture.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
