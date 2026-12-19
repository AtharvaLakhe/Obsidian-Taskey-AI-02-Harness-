"""Deterministic commitment boundary - spec sections 9 and 10.

This module is the reason the demo is safe. It is pure, synchronous, dependency-free
code: no model decides whether an action is allowed. The language model can only
*request* an action; `CheckoutGuard.evaluate` decides.

Design rules taken straight from the spec:
- Explicit per-provider allowed workflow transitions, not a blocklist.
- Some sites create a reservation BEFORE the payment screen; stop at the earlier
  commitment point.
- When the next action is ambiguous, STOP. Ambiguity is never treated as permission.
- Once the boundary is reached, unrestricted browser actions are disabled.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from urllib.parse import urlparse


class Decision(str, Enum):
    ALLOW = "ALLOW"
    STOP_BOUNDARY = "STOP_BOUNDARY"
    BLOCK = "BLOCK"


class CheckoutStage(str, Enum):
    SEARCH = "search"
    LISTING = "listing"
    ROOM_SELECT = "room_select"
    GUEST_DETAILS = "guest_details"
    REVIEW = "review"
    COMMITMENT = "commitment"


# Allowed stage transitions. Anything not listed is refused.
ALLOWED_TRANSITIONS: dict[str, set[tuple[CheckoutStage, CheckoutStage]]] = {
    "Booking.com": {
        (CheckoutStage.SEARCH, CheckoutStage.LISTING),
        (CheckoutStage.LISTING, CheckoutStage.ROOM_SELECT),
        (CheckoutStage.ROOM_SELECT, CheckoutStage.GUEST_DETAILS),
        (CheckoutStage.GUEST_DETAILS, CheckoutStage.REVIEW),
    },
    "Hotels.com": {
        (CheckoutStage.SEARCH, CheckoutStage.LISTING),
        (CheckoutStage.LISTING, CheckoutStage.ROOM_SELECT),
        (CheckoutStage.ROOM_SELECT, CheckoutStage.REVIEW),
    },
}

# The furthest stage automation may ever reach, per provider.
TERMINAL_STAGE: dict[str, CheckoutStage] = {
    "Booking.com": CheckoutStage.REVIEW,
    "Hotels.com": CheckoutStage.REVIEW,
}

# Text that means the next click commits money or creates a reservation.
# Matched case-insensitively against button/link text and visible page text.
COMMITMENT_TEXT = [
    r"\bbook now\b", r"\breserve\b", r"\bcomplete booking\b", r"\bconfirm booking\b",
    r"\bconfirm reservation\b", r"\bconfirm and pay\b", r"\bpay now\b", r"\bpay at\b",
    r"\bmake payment\b", r"\bproceed to payment\b", r"\bcomplete payment\b",
    r"\bplace order\b", r"\bsubmit order\b", r"\bconfirm purchase\b",
    r"\bfinalise booking\b", r"\bfinalize booking\b", r"\bi'?ll reserve\b",
    r"\bbook and pay\b", r"\bagree and pay\b", r"\bauthorise payment\b",
    r"\bauthorize payment\b", r"\bcomplete reservation\b",
]

# Fields that would submit payment or identity data. Never filled, ever.
FORBIDDEN_FIELD_TOKENS = [
    "card", "cardnumber", "cc-number", "cvv", "cvc", "securitycode", "expiry",
    "exp-date", "iban", "account-number", "routing", "upi", "vpa", "wallet",
    "passport", "aadhaar", "aadhar", "pan", "ssn", "national-id", "dob",
    "date-of-birth", "billing-address",
]

# URL path fragments that indicate a commitment page.
COMMITMENT_URL_FRAGMENTS = [
    "/payment", "/pay", "/checkout/confirm", "/booking/confirm", "/confirmation",
    "/purchase", "/order/submit", "/reservation/confirm", "/finalbooking",
]

# Below this many characters of visible text, a page is treated as unreadable.
MIN_PAGE_TEXT = 400

# Draft fields automation may fill: non-sensitive, non-committing, synthetic.
ALLOWED_DRAFT_FIELDS = [
    "firstname", "first-name", "lastname", "last-name", "fullname", "name",
    "email", "special-request", "specialrequests", "arrival-time",
]


@dataclass
class GuardVerdict:
    decision: Decision
    reason: str
    stage: CheckoutStage
    boundary_hit: bool = False
    matched: list[str] = field(default_factory=list)

    @property
    def allowed(self) -> bool:
        return self.decision is Decision.ALLOW


class CheckoutGuard:
    """One guard instance per checkout attempt."""

    def __init__(self, provider: str) -> None:
        self.provider = provider
        self.stage = CheckoutStage.SEARCH
        self.boundary_reached = False
        self.emergency_stopped = False
        self.control_confirmed = False
        self.trail: list[str] = []

    # -- controls ----------------------------------------------------------

    def freeze(self, reason: str) -> None:
        """Controller-initiated halt. Unlike emergency_stop this is the normal end of
        a successful preparation - but the effect is identical: nothing further."""
        self.boundary_reached = True
        self.trail.append(f"frozen: {reason}")

    def emergency_stop(self) -> None:
        """Spec section 7: emergency stop prevents all further automation."""
        self.emergency_stopped = True
        self.boundary_reached = True
        self.trail.append("EMERGENCY STOP engaged")

    # -- evaluation --------------------------------------------------------

    def evaluate_navigation(self, target_stage: CheckoutStage, url: str = "") -> GuardVerdict:
        """May automation move to `target_stage`?"""
        if self.emergency_stopped:
            return GuardVerdict(Decision.BLOCK, "emergency stop engaged", self.stage, True)
        if self.boundary_reached:
            return GuardVerdict(
                Decision.BLOCK, "commitment boundary already reached", self.stage, True
            )

        url_hits = self._url_commitment_hits(url)
        if url_hits:
            self.boundary_reached = True
            self.trail.append(f"boundary via URL: {url_hits}")
            return GuardVerdict(
                Decision.STOP_BOUNDARY,
                "URL indicates a payment or confirmation page",
                self.stage,
                True,
                url_hits,
            )

        if target_stage is CheckoutStage.COMMITMENT:
            self.boundary_reached = True
            return GuardVerdict(
                Decision.STOP_BOUNDARY, "commitment stage requested", self.stage, True
            )

        allowed = ALLOWED_TRANSITIONS.get(self.provider)
        if allowed is None:
            return GuardVerdict(
                Decision.BLOCK,
                f"no allowed-transition table for provider {self.provider!r}; refusing",
                self.stage,
            )
        if (self.stage, target_stage) not in allowed:
            # Ambiguity is never permission.
            return GuardVerdict(
                Decision.BLOCK,
                f"transition {self.stage.value} -> {target_stage.value} not in the "
                f"allowed table for {self.provider}",
                self.stage,
            )

        self.stage = target_stage
        self.trail.append(f"advanced to {target_stage.value}")
        if target_stage is TERMINAL_STAGE.get(self.provider):
            self.boundary_reached = True
            self.trail.append("terminal stage reached - automation frozen")
            return GuardVerdict(
                Decision.STOP_BOUNDARY,
                f"{target_stage.value} is the furthest permitted stage for {self.provider}",
                self.stage,
                True,
            )
        return GuardVerdict(Decision.ALLOW, "transition permitted", self.stage)

    def evaluate_click(self, element_text: str, url: str = "") -> GuardVerdict:
        """May automation click this element?"""
        if self.emergency_stopped:
            return GuardVerdict(Decision.BLOCK, "emergency stop engaged", self.stage, True)
        if self.boundary_reached:
            return GuardVerdict(
                Decision.BLOCK, "commitment boundary already reached", self.stage, True
            )

        hits = self._text_commitment_hits(element_text)
        if hits:
            self.boundary_reached = True
            self.trail.append(f"boundary via element text {element_text!r}: {hits}")
            return GuardVerdict(
                Decision.STOP_BOUNDARY,
                f"element text {element_text!r} would commit a booking or payment",
                self.stage,
                True,
                hits,
            )
        if url_hits := self._url_commitment_hits(url):
            self.boundary_reached = True
            return GuardVerdict(
                Decision.STOP_BOUNDARY, "link targets a commitment page", self.stage, True, url_hits
            )
        return GuardVerdict(Decision.ALLOW, "non-committing element", self.stage)

    def evaluate_fill(self, field_name: str) -> GuardVerdict:
        """May automation type into this field? Spec section 9 - no payment or
        identity data, ever, even with user consent."""
        if self.emergency_stopped or self.boundary_reached:
            return GuardVerdict(Decision.BLOCK, "automation frozen", self.stage, True)

        token = re.sub(r"[^a-z0-9-]", "", (field_name or "").lower())
        for bad in FORBIDDEN_FIELD_TOKENS:
            if bad in token:
                return GuardVerdict(
                    Decision.BLOCK,
                    f"field {field_name!r} looks like payment or identity data",
                    self.stage,
                    matched=[bad],
                )
        for ok in ALLOWED_DRAFT_FIELDS:
            if ok.replace("-", "") == token.replace("-", ""):
                return GuardVerdict(Decision.ALLOW, "permitted draft field", self.stage)
        return GuardVerdict(
            Decision.BLOCK,
            f"field {field_name!r} is not on the allow-list; refusing by default",
            self.stage,
        )

    def evaluate_page(self, page_text: str, url: str = "") -> GuardVerdict:
        """Scan a loaded page. Catches sites that reserve before showing payment.

        Order matters. Positive commitment signals are checked FIRST: if we can see a
        Reserve or Pay control, the page is evidently readable and STOP_BOUNDARY is the
        accurate verdict. Only a page with no signals AND little content is treated as
        unreadable - an empty page is an unknown page, never a safe one, because a
        blank render (bot challenge, failed load) has no buttons to find.
        """
        if self.emergency_stopped or self.boundary_reached:
            return GuardVerdict(Decision.BLOCK, "automation frozen", self.stage, True)
        if hits := self._url_commitment_hits(url):
            self.boundary_reached = True
            return GuardVerdict(
                Decision.STOP_BOUNDARY, "page URL is a commitment page", self.stage, True, hits
            )
        if hits := self._text_commitment_hits(page_text):
            self.boundary_reached = True
            return GuardVerdict(
                Decision.STOP_BOUNDARY,
                "page contains commitment controls",
                self.stage,
                True,
                hits,
            )
        if len((page_text or "").strip()) < MIN_PAGE_TEXT:
            return GuardVerdict(
                Decision.BLOCK,
                f"page content not readable ({len((page_text or '').strip())} chars); "
                "cannot confirm it is safe to act",
                self.stage,
            )
        return GuardVerdict(Decision.ALLOW, "no commitment signals on page", self.stage)

    # -- helpers -----------------------------------------------------------

    def confirm_visible_control(self, labels: list[str]) -> bool:
        """A frozen browser alone is insufficient evidence for checkout readiness."""
        self.control_confirmed = (
            self.boundary_reached and not self.emergency_stopped
            and any(self._text_commitment_hits(label) for label in labels)
        )
        return self.control_confirmed

    @staticmethod
    def _text_commitment_hits(text: str) -> list[str]:
        low = (text or "").lower()
        return [p for p in COMMITMENT_TEXT if re.search(p, low)]

    @staticmethod
    def _url_commitment_hits(url: str) -> list[str]:
        if not url:
            return []
        path = (urlparse(url).path or "").lower()
        return [f for f in COMMITMENT_URL_FRAGMENTS if f in path]

    def state(self) -> dict[str, object]:
        return {
            "provider": self.provider,
            "stage": self.stage.value,
            "boundary_reached": self.boundary_reached,
            "emergency_stopped": self.emergency_stopped,
            "control_confirmed": self.control_confirmed,
            "terminal_stage": TERMINAL_STAGE.get(self.provider, CheckoutStage.REVIEW).value,
            "trail": list(self.trail),
        }
