"""Commitment-guard tests. Fixtures only - never a real purchase flow.

Taskey 1.2.0 rule: automation may reach the provider's payment page with the
traveller's details filled in, and must stop there with nothing entered.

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

LISTING = "https://www.booking.com/hotel/gb/x.en-gb.html?checkin=2027-03-10"
BOOK = "https://secure.booking.com/book.html?hotel_id=1"
PAYMENT_TEXT = ("Final step. How do you want to pay? Card number Cardholder name "
                "Expiry date CVC. Your payment details are secure. " * 6)


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASSES
    if condition:
        PASSES += 1
        print(f"  PASS  {label}")
    else:
        FAILURES.append(f"{label} :: {detail}")
        print(f"  FAIL  {label}  {detail}")


def at_details() -> CheckoutGuard:
    g = CheckoutGuard("Booking.com")
    g.evaluate_navigation(CheckoutStage.LISTING, url=LISTING)
    g.evaluate_navigation(CheckoutStage.ROOM_SELECT, url=LISTING)
    g.evaluate_control("room_table_submit", "I'll reserve")
    g.evaluate_navigation(CheckoutStage.GUEST_DETAILS, url=BOOK)
    return g


def test_happy_path_reaches_payment_and_freezes() -> None:
    print("\n[happy path] Booking.com walks to the payment page, then freezes")
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_navigation(CheckoutStage.LISTING, url=LISTING)
    check("search -> listing allowed", v.decision is Decision.ALLOW, v.reason)
    v = g.evaluate_navigation(CheckoutStage.ROOM_SELECT, url=LISTING)
    check("listing -> room_select allowed", v.decision is Decision.ALLOW, v.reason)
    v = g.evaluate_control("room_table_submit", "I’ll\xa0reserve")
    check("room-table 'I'll reserve' allowed (curly quote, nbsp)", v.allowed, v.reason)
    v = g.evaluate_navigation(CheckoutStage.GUEST_DETAILS, url=BOOK)
    check("room_select -> guest_details allowed", v.allowed, v.reason)
    v = g.evaluate_control("details_submit", "Next: Final details")
    check("'Next: Final details' allowed", v.allowed, v.reason)
    v = g.evaluate_navigation(CheckoutStage.PAYMENT, url=BOOK)
    check("guest_details -> payment is the terminal stop", v.decision is Decision.STOP_BOUNDARY, v.reason)
    v = g.arrive_payment(PAYMENT_TEXT, BOOK, ["Complete booking"], has_card_fields=True)
    check("payment page confirmed on evidence", v.decision is Decision.STOP_BOUNDARY, v.reason)
    check("at_payment flagged", g.at_payment)
    check("click after payment blocked", g.evaluate_control("details_submit", "Next: Final details").decision is Decision.BLOCK)
    check("fill after payment blocked", g.evaluate_fill("firstname", "given-name").decision is Decision.BLOCK)


def test_only_declared_controls_at_declared_stages() -> None:
    print("\n[controls] allow-list, not wording")
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_control("room_table_submit", "I'll reserve")
    check("reserve refused before room_select", v.decision is Decision.BLOCK, v.reason)
    g = at_details()
    v = g.evaluate_control("room_table_submit", "I'll reserve")
    check("reserve refused on guest details", v.decision is Decision.BLOCK, v.reason)
    for label in ["Complete booking", "Book now", "Next: Final details and pay",
                  "Confirm and pay", "Next", ""]:
        g = at_details()
        v = g.evaluate_control("details_submit", label)
        check(f"details submit labelled {label!r} refused", v.decision is Decision.BLOCK, v.reason)
    g = at_details()
    v = g.evaluate_control("complete_booking", "Complete booking")
    check("undeclared control refused", v.decision is Decision.BLOCK, v.reason)
    g = CheckoutGuard("Hotels.com")
    g.evaluate_navigation(CheckoutStage.LISTING)
    g.evaluate_navigation(CheckoutStage.ROOM_SELECT)
    v = g.evaluate_control("room_table_submit", "Reserve")
    check("provider without declared controls refused", v.decision is Decision.BLOCK, v.reason)


def test_changed_room_button_label_refused() -> None:
    print("\n[controls] the room button slot with different wording is refused")
    for label in ["Book now", "Reserve and pay", "Pay now", "Complete reservation"]:
        g = CheckoutGuard("Booking.com")
        g.evaluate_navigation(CheckoutStage.LISTING, url=LISTING)
        g.evaluate_navigation(CheckoutStage.ROOM_SELECT, url=LISTING)
        v = g.evaluate_control("room_table_submit", label)
        check(f"{label!r} refused", v.decision is Decision.BLOCK, v.reason)


def test_stage_skipping_and_foreign_hosts_refused() -> None:
    print("\n[transitions] skipping a stage or leaving the provider is refused")
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_navigation(CheckoutStage.PAYMENT)
    check("search -> payment refused", v.decision is Decision.BLOCK, v.reason)
    g = CheckoutGuard("Booking.com")
    g.evaluate_navigation(CheckoutStage.LISTING, url=LISTING)
    v = g.evaluate_navigation(CheckoutStage.GUEST_DETAILS, url=BOOK)
    check("listing -> guest_details refused", v.decision is Decision.BLOCK, v.reason)
    for url in ["https://booking.com.evil.example/hotel/x", "http://www.booking.com/hotel/x",
                "https://pay.example.com/checkout"]:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_navigation(CheckoutStage.LISTING, url=url)
        check(f"host {url[:36]!r} refused", v.decision is Decision.BLOCK, v.reason)


def test_unknown_provider_refused() -> None:
    print("\n[transitions] unknown provider refused by default")
    g = CheckoutGuard("SketchyTravel.xyz")
    v = g.evaluate_navigation(CheckoutStage.LISTING)
    check("unknown provider blocked", v.decision is Decision.BLOCK, v.reason)


def test_commitment_text_classification() -> None:
    print("\n[clicks] commitment wording stops automation")
    for text in ["Book now", "Reserve", "Complete booking", "Confirm and pay", "Pay now",
                 "Proceed to payment", "Place order", "Confirm reservation", "I'll reserve",
                 "Book and pay", "Complete reservation", "CONFIRM BOOKING", "  pay at property  "]:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_click(text)
        check(f"click {text!r} stopped", v.decision is Decision.STOP_BOUNDARY, v.reason)


def test_commitment_urls() -> None:
    print("\n[urls] payment/confirmation paths stop automation")
    for url in ["https://www.booking.com/booking/confirm?x=1", "https://secure.booking.com/payment",
                "https://secure.booking.com/confirmation", "https://www.booking.com/purchase"]:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_navigation(CheckoutStage.LISTING, url=url)
        check(f"url {url[:46]!r} stopped", v.decision is Decision.STOP_BOUNDARY, v.reason)


def test_reserve_before_payment_page() -> None:
    print("\n[page scan] an arbitrary page offering Reserve is a boundary")
    page = ("Your stay at Royal National Hotel. 5 nights, 2 adults. Total Rs. 108,301. "
            "By clicking Reserve, your room will be held and the reservation created. Reserve")
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_page(page, url=LISTING)
    check("reservation-before-payment detected", v.decision is Decision.STOP_BOUNDARY, v.reason)
    check("boundary set from page scan", g.boundary_reached)


def test_payment_fields_never_filled() -> None:
    print("\n[fields] payment and document fields refused, even on guest details")
    cases = [("cardNumber", ""), ("cc-number", ""), ("x", "cc-number"), ("x", "cc-csc"),
             ("x", "cc-exp"), ("x", "cc-name"), ("cvv", ""), ("cvc", ""), ("expiry", ""),
             ("iban", ""), ("upi_vpa", ""), ("wallet_pin", ""), ("passport_number", ""),
             ("aadhaar", ""), ("ssn", ""), ("billing-address-1", ""), ("password", "current-password"),
             ("otp", "one-time-code")]
    for name, auto in cases:
        g = at_details()
        v = g.evaluate_fill(name, auto)
        check(f"fill {name!r}/{auto!r} blocked", v.decision is Decision.BLOCK, v.reason)


def test_profile_fields_allowed_on_guest_details_only() -> None:
    print("\n[fields] traveller profile fields allowed on guest details")
    for name, auto in [("firstname", "given-name"), ("lastname", "family-name"), ("email", "email"),
                       ("phoneNumber", "tel-national"), ("countryCode", "tel-country-code"),
                       ("cc1", "country"), ("email_confirm", "")]:
        g = at_details()
        v = g.evaluate_fill(name, auto)
        check(f"fill {name!r}/{auto!r} allowed", v.allowed, v.reason)
    g = CheckoutGuard("Booking.com")
    v = g.evaluate_fill("firstname", "given-name")
    check("profile field refused before guest details", v.decision is Decision.BLOCK, v.reason)


def test_unknown_field_refused_by_default() -> None:
    print("\n[fields] unknown field refused by default (allow-list)")
    g = at_details()
    v = g.evaluate_fill("mystery_input_42", "")
    check("unknown field blocked", v.decision is Decision.BLOCK, v.reason)


def test_payment_page_needs_positive_evidence() -> None:
    print("\n[payment] 'at payment' is never claimed without evidence")
    cases = [
        ("no commitment control", PAYMENT_TEXT, BOOK, ["Back"], True),
        ("no payment signal", "Your booking details. " * 40, BOOK, ["Complete booking"], False),
        ("blank page", "", BOOK, ["Complete booking"], True),
        ("foreign host", PAYMENT_TEXT, "https://pay.example.com/x", ["Complete booking"], True),
    ]
    for label, text, url, labels, card in cases:
        g = at_details()
        g.evaluate_navigation(CheckoutStage.PAYMENT, url=BOOK)
        v = g.arrive_payment(text, url, labels, card)
        check(f"{label}: not confirmed", v.decision is Decision.BLOCK and not g.at_payment, v.reason)
    g = at_details()
    v = g.arrive_payment(PAYMENT_TEXT, BOOK, ["Complete booking"], True)
    check("cannot claim payment from guest details", v.decision is Decision.BLOCK, v.reason)


def test_empty_page_is_not_safe() -> None:
    print("\n[page scan] an unreadable page is NOT treated as safe")
    for label, text in [("empty", ""), ("whitespace", "   \n\t  "),
                        ("challenge stub", "Please wait while we verify your browser")]:
        g = CheckoutGuard("Booking.com")
        v = g.evaluate_page(text, url=LISTING)
        check(f"{label} page blocked", v.decision is Decision.BLOCK, v.reason)
        check(f"{label} page does not claim a boundary", not g.boundary_reached)
        v = g.evaluate_readable(text)
        check(f"{label} page not readable", v.decision is Decision.BLOCK, v.reason)


def test_emergency_stop() -> None:
    print("\n[emergency stop] halts everything, including the payment claim")
    g = at_details()
    g.emergency_stop()
    check("nav blocked", g.evaluate_navigation(CheckoutStage.PAYMENT).decision is Decision.BLOCK)
    check("control blocked", g.evaluate_control("details_submit", "Next: Final details").decision is Decision.BLOCK)
    check("fill blocked", g.evaluate_fill("firstname", "given-name").decision is Decision.BLOCK)
    check("payment claim blocked",
          g.arrive_payment(PAYMENT_TEXT, BOOK, ["Complete booking"], True).decision is Decision.BLOCK)


def test_freeze_halts() -> None:
    print("\n[freeze] controller halt is final")
    g = CheckoutGuard("Booking.com")
    g.evaluate_navigation(CheckoutStage.LISTING, url=LISTING)
    g.freeze("done")
    check("boundary recorded", g.boundary_reached)
    check("nav blocked after freeze",
          g.evaluate_navigation(CheckoutStage.ROOM_SELECT).decision is Decision.BLOCK)


def main() -> int:
    print("=" * 66)
    print("COMMITMENT GUARD - fixture tests (no real purchase flow touched)")
    print("=" * 66)
    for fn in [
        test_happy_path_reaches_payment_and_freezes,
        test_only_declared_controls_at_declared_stages,
        test_changed_room_button_label_refused,
        test_stage_skipping_and_foreign_hosts_refused,
        test_unknown_provider_refused,
        test_commitment_text_classification,
        test_commitment_urls,
        test_reserve_before_payment_page,
        test_payment_fields_never_filled,
        test_profile_fields_allowed_on_guest_details_only,
        test_unknown_field_refused_by_default,
        test_payment_page_needs_positive_evidence,
        test_empty_page_is_not_safe,
        test_emergency_stop,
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
