"""Deterministic commitment boundary.

This module is the reason checkout automation is safe. It is pure, synchronous,
dependency-free code: no model decides whether an action is allowed. The browser
driver can only *ask*; the guard decides.

Taskey 1.2.0 rule (user decision): automation goes all the way to the provider's
payment page and stops there with nothing entered. It never types into a payment
field and never clicks Pay / Complete booking / Confirm.

How that stays safe:
- Clicks are an allow-list, not a block-list. Each provider declares the exact
  non-binding controls automation may press, at the exact stage it may press them
  (e.g. Booking.com's room-table "I'll reserve", which only opens the guest form).
  Any other control is refused, whatever its wording.
- Form fields are allowed by their standard HTML `autocomplete` type (given-name,
  email, tel-national...). Card fields are always `cc-*`; those, and anything
  payment- or document-like, are refused. Unknown fields are refused by default.
  Fields may only be filled on the guest-details step.
- "At the payment page" is claimed only on positive evidence: the provider's own
  host, the expected stage, and visible payment signals plus a commitment control.
  An unreadable page is an unknown page, never a safe one.
- Once the payment page (or any boundary) is reached, everything is frozen.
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
    PAYMENT = "payment"
    COMMITMENT = "commitment"


# Allowed stage transitions. Anything not listed is refused.
ALLOWED_TRANSITIONS: dict[str, set[tuple[CheckoutStage, CheckoutStage]]] = {
    "Booking.com": {
        (CheckoutStage.SEARCH, CheckoutStage.LISTING),
        (CheckoutStage.LISTING, CheckoutStage.ROOM_SELECT),
        (CheckoutStage.ROOM_SELECT, CheckoutStage.GUEST_DETAILS),
        (CheckoutStage.GUEST_DETAILS, CheckoutStage.PAYMENT),
    },
    "Hotels.com": {
        (CheckoutStage.SEARCH, CheckoutStage.LISTING),
        (CheckoutStage.LISTING, CheckoutStage.ROOM_SELECT),
        (CheckoutStage.ROOM_SELECT, CheckoutStage.REVIEW),
    },
}

# The furthest stage automation may ever reach, per provider.
TERMINAL_STAGE: dict[str, CheckoutStage] = {
    "Booking.com": CheckoutStage.PAYMENT,
    "Hotels.com": CheckoutStage.REVIEW,
}

# Hosts automation may be on, per provider. Navigation anywhere else is refused.
PROVIDER_HOSTS: dict[str, set[str]] = {
    "Booking.com": {"www.booking.com", "secure.booking.com"},
    "Hotels.com": {"www.hotels.com"},
}


@dataclass(frozen=True)
class Control:
    stage: CheckoutStage
    label: re.Pattern[str]
    advances_to: CheckoutStage
    why: str


# The ONLY controls automation may click. Exact label match after normalisation, at
# the stated stage only. Verified against the live Booking.com flow on 2026-12-19.
NON_BINDING_CONTROLS: dict[str, dict[str, Control]] = {
    "Booking.com": {
        "room_table_submit": Control(
            CheckoutStage.ROOM_SELECT,
            re.compile(r"(i'?ll reserve|reserve)"),
            CheckoutStage.GUEST_DETAILS,
            "selects the room and opens the guest-details form; creates no booking",
        ),
        "details_submit": Control(
            CheckoutStage.GUEST_DETAILS,
            re.compile(r"next:? ?final details"),
            CheckoutStage.PAYMENT,
            "moves to Booking.com's final step, where payment is entered; creates no booking",
        ),
    },
}

# Text that means a click commits money or creates a reservation. Used to classify
# arbitrary controls and pages; it never grants permission.
COMMITMENT_TEXT = [
    r"\bbook now\b", r"\breserve\b", r"\bcomplete booking\b", r"\bconfirm booking\b",
    r"\bconfirm reservation\b", r"\bconfirm and pay\b", r"\bpay now\b", r"\bpay at\b",
    r"\bmake payment\b", r"\bproceed to payment\b", r"\bcomplete payment\b",
    r"\bplace order\b", r"\bsubmit order\b", r"\bconfirm purchase\b",
    r"\bfinalise booking\b", r"\bfinalize booking\b", r"\bi'?ll reserve\b",
    r"\bbook and pay\b", r"\bagree and pay\b", r"\bauthorise payment\b",
    r"\bauthorize payment\b", r"\bcomplete reservation\b",
]

# Evidence that a page is the payment step.
PAYMENT_PAGE_TEXT = [
    r"\bpayment\b", r"\bcard number\b", r"\bcardholder\b", r"\bhow (?:do )?you want to pay\b",
    r"\bpayment method\b", r"\bpay (?:now|online|at the property)\b", r"\bcvc\b", r"\bcvv\b",
]

# Fields that would carry payment or identity-document data. Never filled, ever.
FORBIDDEN_FIELD_TOKENS = [
    "card", "cardnumber", "cc-number", "ccnumber", "cvv", "cvc", "securitycode",
    "expiry", "exp-date", "iban", "account-number", "routing", "upi", "vpa",
    "wallet", "passport", "aadhaar", "aadhar", "ssn", "national-id", "billing",
    "password", "otp", "pin",
]

# Standard autocomplete types automation may fill from the traveller profile.
ALLOWED_AUTOCOMPLETE = {
    "given-name", "family-name", "name", "email", "tel", "tel-national",
    "tel-country-code", "country", "country-name", "sex", "bday", "bday-day",
    "bday-month", "bday-year", "honorific-prefix",
}

# Field names allowed when a site omits autocomplete. Exact match after
# normalisation; anything else is refused.
ALLOWED_DRAFT_FIELDS = {
    "firstname", "lastname", "fullname", "name", "email", "emailconfirm",
    "phone", "phonenumber", "mobile", "mobilenumber", "countrycode",
    "specialrequests", "remarks", "arrivaltime",
}

# URL path fragments that indicate a commitment or confirmation page.
COMMITMENT_URL_FRAGMENTS = [
    "/payment", "/pay", "/checkout/confirm", "/booking/confirm", "/confirmation",
    "/purchase", "/order/submit", "/reservation/confirm", "/finalbooking",
]

# Below this many characters of visible text, a page is treated as unreadable.
MIN_PAGE_TEXT = 400


def normalise_label(text: str) -> str:
    text = (text or "").replace("\xa0", " ").replace("’", "'").strip().lower()
    return re.sub(r"\s+", " ", text)


def _field_token(name: str) -> str:
    return re.sub(r"[^a-z0-9-]", "", (name or "").lower())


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
        self.at_payment = False
        self.trail: list[str] = []

    # -- controls ----------------------------------------------------------

    def freeze(self, reason: str) -> None:
        """Controller-initiated halt. The effect is identical to a boundary:
        nothing further is permitted."""
        self.boundary_reached = True
        self.trail.append(f"frozen: {reason}")

    def emergency_stop(self) -> None:
        """Emergency stop prevents all further automation."""
        self.emergency_stopped = True
        self.boundary_reached = True
        self.trail.append("EMERGENCY STOP engaged")

    def _frozen(self) -> GuardVerdict | None:
        if self.emergency_stopped:
            return GuardVerdict(Decision.BLOCK, "emergency stop engaged", self.stage, True)
        if self.boundary_reached:
            return GuardVerdict(Decision.BLOCK, "commitment boundary already reached",
                                self.stage, True)
        return None

    def _host_allowed(self, url: str) -> bool:
        hosts = PROVIDER_HOSTS.get(self.provider)
        if not url or hosts is None:
            return hosts is None  # providers without a host table rely on stage rules
        parsed = urlparse(url)
        return parsed.scheme == "https" and parsed.netloc in hosts

    # -- evaluation --------------------------------------------------------

    def evaluate_navigation(self, target_stage: CheckoutStage, url: str = "") -> GuardVerdict:
        """May automation move to `target_stage`?"""
        if frozen := self._frozen():
            return frozen

        if url and not self._host_allowed(url):
            return GuardVerdict(Decision.BLOCK,
                                f"{urlparse(url).netloc or url!r} is not a {self.provider} host",
                                self.stage)

        url_hits = self._url_commitment_hits(url)
        if url_hits:
            self.boundary_reached = True
            self.trail.append(f"boundary via URL: {url_hits}")
            return GuardVerdict(Decision.STOP_BOUNDARY,
                                "URL indicates a payment or confirmation page",
                                self.stage, True, url_hits)

        if target_stage is CheckoutStage.COMMITMENT:
            self.boundary_reached = True
            return GuardVerdict(Decision.STOP_BOUNDARY, "commitment stage requested",
                                self.stage, True)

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

    def evaluate_control(self, control_key: str, label: str) -> GuardVerdict:
        """May automation click this specific, declared control?

        The only path by which a click can be allowed. The label must exactly match
        the provider's declared non-binding control for the current stage.
        """
        if frozen := self._frozen():
            return frozen
        control = NON_BINDING_CONTROLS.get(self.provider, {}).get(control_key)
        if control is None:
            return GuardVerdict(Decision.BLOCK,
                                f"{control_key!r} is not a declared control for {self.provider}",
                                self.stage)
        if self.stage is not control.stage:
            return GuardVerdict(
                Decision.BLOCK,
                f"{control_key!r} is only allowed at {control.stage.value}, not {self.stage.value}",
                self.stage,
            )
        text = normalise_label(label)
        if not control.label.fullmatch(text):
            # Same button slot, different wording: the site may have changed what the
            # button does. Refuse rather than guess.
            return GuardVerdict(Decision.BLOCK,
                                f"label {label!r} does not match the declared control",
                                self.stage)
        self.trail.append(f"allowed {control_key} ({text})")
        return GuardVerdict(Decision.ALLOW, f"known non-binding step: {control.why}",
                            self.stage)

    def evaluate_click(self, element_text: str, url: str = "") -> GuardVerdict:
        """Classify an arbitrary element. Commitment wording stops automation;
        anything else is merely 'non-committing' - it is NOT a licence to click,
        which only `evaluate_control` grants."""
        if frozen := self._frozen():
            return frozen

        hits = self._text_commitment_hits(element_text)
        if hits:
            self.boundary_reached = True
            self.trail.append(f"boundary via element text {element_text!r}: {hits}")
            return GuardVerdict(Decision.STOP_BOUNDARY,
                                f"element text {element_text!r} would commit a booking or payment",
                                self.stage, True, hits)
        if url_hits := self._url_commitment_hits(url):
            self.boundary_reached = True
            return GuardVerdict(Decision.STOP_BOUNDARY, "link targets a commitment page",
                                self.stage, True, url_hits)
        return GuardVerdict(Decision.ALLOW, "non-committing element", self.stage)

    def evaluate_fill(self, field_name: str, autocomplete: str = "") -> GuardVerdict:
        """May automation type the traveller profile into this field?

        Only on the guest-details step. Payment and document fields are never
        filled, with or without the user's consent.
        """
        if frozen := self._frozen():
            return GuardVerdict(Decision.BLOCK, "automation frozen", self.stage, True)
        if self.stage is not CheckoutStage.GUEST_DETAILS:
            return GuardVerdict(Decision.BLOCK,
                                f"fields may only be filled on guest details, not {self.stage.value}",
                                self.stage)

        auto = (autocomplete or "").strip().lower()
        if auto.startswith("cc-") or auto.startswith("transaction-"):
            return GuardVerdict(Decision.BLOCK, f"autocomplete {auto!r} is payment data",
                                self.stage, matched=[auto])
        token = _field_token(field_name)
        for bad in FORBIDDEN_FIELD_TOKENS:
            if bad in token:
                return GuardVerdict(Decision.BLOCK,
                                    f"field {field_name!r} looks like payment or identity-document data",
                                    self.stage, matched=[bad])
        if auto in ALLOWED_AUTOCOMPLETE:
            return GuardVerdict(Decision.ALLOW, f"profile field ({auto})", self.stage)
        if token.replace("-", "") in ALLOWED_DRAFT_FIELDS:
            return GuardVerdict(Decision.ALLOW, "profile field (by name)", self.stage)
        return GuardVerdict(Decision.BLOCK,
                            f"field {field_name!r} is not on the allow-list; refusing by default",
                            self.stage)

    def evaluate_readable(self, page_text: str) -> GuardVerdict:
        """Is there enough on the page to act on at all? An empty page is an unknown
        page - a bot challenge or failed load has no buttons to find."""
        if frozen := self._frozen():
            return frozen
        size = len((page_text or "").strip())
        if size < MIN_PAGE_TEXT:
            return GuardVerdict(Decision.BLOCK,
                                f"page content not readable ({size} chars); cannot confirm it is safe to act",
                                self.stage)
        return GuardVerdict(Decision.ALLOW, "page readable", self.stage)

    def evaluate_page(self, page_text: str, url: str = "") -> GuardVerdict:
        """Scan an arbitrary page for commitment signals. Catches sites that reserve
        before showing payment.

        Positive commitment signals are checked FIRST: if we can see a Reserve or Pay
        control the page is evidently readable and STOP_BOUNDARY is accurate. Only a
        page with no signals AND little content is treated as unreadable.
        """
        if frozen := self._frozen():
            return frozen
        if hits := self._url_commitment_hits(url):
            self.boundary_reached = True
            return GuardVerdict(Decision.STOP_BOUNDARY, "page URL is a commitment page",
                                self.stage, True, hits)
        if hits := self._text_commitment_hits(page_text):
            self.boundary_reached = True
            return GuardVerdict(Decision.STOP_BOUNDARY, "page contains commitment controls",
                                self.stage, True, hits)
        readable = self.evaluate_readable(page_text)
        if not readable.allowed:
            return readable
        return GuardVerdict(Decision.ALLOW, "no commitment signals on page", self.stage)

    def arrive_payment(self, page_text: str, url: str, control_labels: list[str],
                       has_card_fields: bool) -> GuardVerdict:
        """Claim 'at the provider's payment page' only on positive evidence, then freeze.

        Requires: the payment stage was reached through declared steps, the page is on
        the provider's own host, it shows payment wording or card fields, and a
        commitment control (Complete booking / Pay) is visible. Otherwise BLOCK, and
        the caller hands the window to the user.
        """
        if self.emergency_stopped:
            return GuardVerdict(Decision.BLOCK, "emergency stop engaged", self.stage, True)
        if self.stage is not CheckoutStage.PAYMENT:
            return GuardVerdict(Decision.BLOCK,
                                f"payment page cannot be claimed from {self.stage.value}",
                                self.stage)
        if not self._host_allowed(url):
            return GuardVerdict(Decision.BLOCK,
                                f"{urlparse(url).netloc!r} is not a {self.provider} host",
                                self.stage)
        readable = len((page_text or "").strip()) >= MIN_PAGE_TEXT
        low = (page_text or "").lower()
        payment_text = [p for p in PAYMENT_PAGE_TEXT if re.search(p, low)]
        commit = [label for label in control_labels if self._text_commitment_hits(label)]
        if not readable or not (payment_text or has_card_fields) or not commit:
            missing = []
            if not readable:
                missing.append("readable content")
            if not (payment_text or has_card_fields):
                missing.append("payment wording or card fields")
            if not commit:
                missing.append("a visible Complete booking / Pay control")
            return GuardVerdict(Decision.BLOCK,
                                "not confirmed as the payment page: missing " + ", ".join(missing),
                                self.stage)
        self.boundary_reached = True
        self.at_payment = True
        self.control_confirmed = True
        self.trail.append(f"at payment page; commitment control left untouched: {commit[0]!r}")
        return GuardVerdict(Decision.STOP_BOUNDARY,
                            "reached the provider's payment page; nothing entered, nothing submitted",
                            self.stage, True, payment_text + [normalise_label(c) for c in commit])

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
        low = normalise_label(text)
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
            "at_payment": self.at_payment,
            "terminal_stage": TERMINAL_STAGE.get(self.provider, CheckoutStage.REVIEW).value,
            "trail": list(self.trail),
        }
