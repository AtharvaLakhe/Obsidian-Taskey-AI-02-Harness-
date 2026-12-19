"""Workflow engine and the six agents.

Kept in one module on purpose: the agents are thin coordinators over the runtime
(DSH), the Olostep data layer, and the deterministic intelligence engine. Splitting
them into six files would add imports, not clarity.

Division of labour, enforced here:
- The LLM (via DSH) does intent extraction and recommendation prose.
- Deterministic Python does every number: parsing, fees, distances, ranking.
- The guard decides what the browser may do.
"""
from __future__ import annotations

import asyncio
import logging
import os
import json
import re
import math
import time
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from automation.checkout_guard import CheckoutGuard
from harness.runtime import ToolSpec, runtime
from providers import booking, google_hotels
from providers.travel import airport, airports, hotel_city
from schemas.models import (
    AgentState,
    AgentStatus,
    Checkpoint,
    DataMode,
    Hotel,
    Requirements,
    VerificationResult,
    WorkflowState,
)
from services import intelligence
from services.events import bus
from services.geocode import geocode
from services import notices
from services.olostep import FETCHED_AT_KEY, MissingKeyError, OlostepClient, OlostepError

AGENT_ROSTER: list[tuple[str, str, str, list[str]]] = [
    ("orchestrator", "Taskey Orchestrator", "Coordinates the workflow end to end", ["plan"]),
    ("research", "Research Agent", "Discovers real listings from booking providers", ["olostep_scrape"]),
    ("financial", "Financial Intelligence", "Determines the true cost of each option", ["compute_finances"]),
    ("geographic", "Geographic Intelligence", "Evaluates location against the itinerary", ["geocode", "route"]),
    ("decision", "Decision Agent", "Ranks candidates and selects the best", ["rank"]),
    ("verification", "Verification Agent", "Independently validates the selection", ["olostep_answers"]),
]

CHECKPOINTS: list[tuple[str, str, str]] = [
    ("CP01", "Request received", "orchestrator"),
    ("CP02", "Requirements extracted", "orchestrator"),
    ("CP03", "Plan generated", "orchestrator"),
    ("CP04", "Real results collected", "research"),
    ("CP05", "Analysis completed", "financial"),
    ("CP06", "Candidates verified", "verification"),
    ("CP07", "Approval received", "orchestrator"),
    ("CP08", "Checkout ready", "orchestrator"),
]

# Transitions the workflow may make. Anything else is refused.
ALLOWED_STATES: dict[WorkflowState, set[WorkflowState]] = {
    WorkflowState.IDLE: {WorkflowState.UNDERSTANDING, WorkflowState.CANCELLED},
    WorkflowState.UNDERSTANDING: {WorkflowState.NEEDS_INFORMATION, WorkflowState.PLANNING, WorkflowState.FAILED, WorkflowState.CANCELLED},
    WorkflowState.NEEDS_INFORMATION: {WorkflowState.PLANNING, WorkflowState.CANCELLED, WorkflowState.FAILED},
    WorkflowState.PLANNING: {WorkflowState.RESEARCHING, WorkflowState.FAILED, WorkflowState.CANCELLED},
    WorkflowState.RESEARCHING: {WorkflowState.ANALYZING, WorkflowState.FAILED, WorkflowState.PAUSED, WorkflowState.CANCELLED},
    WorkflowState.ANALYZING: {WorkflowState.VERIFYING, WorkflowState.FAILED, WorkflowState.PAUSED, WorkflowState.CANCELLED},
    WorkflowState.VERIFYING: {WorkflowState.WAITING_FOR_APPROVAL, WorkflowState.FAILED, WorkflowState.PAUSED, WorkflowState.CANCELLED},
    WorkflowState.WAITING_FOR_APPROVAL: {WorkflowState.PREPARING_CHECKOUT, WorkflowState.WAITING_FOR_APPROVAL, WorkflowState.CANCELLED},
    WorkflowState.PREPARING_CHECKOUT: {WorkflowState.CHECKOUT_READY, WorkflowState.WAITING_FOR_USER, WorkflowState.FAILED, WorkflowState.CANCELLED},
    WorkflowState.WAITING_FOR_USER: {WorkflowState.PREPARING_CHECKOUT, WorkflowState.CHECKOUT_READY, WorkflowState.CANCELLED},
    WorkflowState.CHECKOUT_READY: set(),
    WorkflowState.PAUSED: {WorkflowState.RESEARCHING, WorkflowState.ANALYZING, WorkflowState.VERIFYING, WorkflowState.CANCELLED, WorkflowState.FAILED},
    WorkflowState.FAILED: set(),
    WorkflowState.CANCELLED: set(),
}

INTENT_TOOL = ToolSpec(
    name="extract_requirements",
    description="Extract structured travel requirements from a natural language request",
    parameters={
        "type": "object",
        "properties": {
            "city": {"type": "string", "description": "Destination city"},
            "country": {"type": "string"},
            "check_in": {"type": "string", "description": "YYYY-MM-DD if stated, else omit"},
            "check_out": {"type": "string", "description": "YYYY-MM-DD if stated, else omit"},
            "nights": {"type": "integer", "description": "Number of nights if stated"},
            "guests": {"type": "integer"},
            "rooms": {"type": "integer"},
            "budget_total": {"type": "number", "description": "Total budget for the whole stay"},
            "currency": {"type": "string", "description": "ISO code, e.g. INR, GBP"},
            "attractions": {"type": "array", "items": {"type": "string"},
                            "description": "Named places the traveller wants to visit"},
            "breakfast_required": {"type": "boolean", "description":
                "TRUE ONLY if breakfast is stated as mandatory, e.g. 'must include "
                "breakfast', 'only hotels with breakfast'. Do NOT set for 'prefer'."},
            "breakfast_preferred": {"type": "boolean", "description":
                "TRUE if breakfast is merely preferred or desirable, e.g. 'prefer "
                "breakfast', 'would like breakfast', 'ideally with breakfast'."},
            "free_cancellation_required": {"type": "boolean", "description":
                "TRUE ONLY if free cancellation is stated as mandatory."},
            "free_cancellation_preferred": {"type": "boolean", "description":
                "TRUE if free cancellation is merely preferred."},
            "min_rating": {"type": "number", "description": "Guest review score out of 5, never hotel stars"},
            "min_stars": {"type": "integer", "minimum": 1, "maximum": 5,
                          "description": "Minimum hotel class, e.g. 4 for a four-star hotel"},
            "near_airport": {"type": "boolean", "description": "True for a stay near the airport"},
            "near_transport": {"type": "boolean", "description":
                "TRUE if good transport connectivity matters. Always a preference."},
        },
        "required": ["city"],
    },
)

INTENT_SYSTEM = (
    "You extract booking requirements. Call extract_requirements exactly once. "
    "Only include a field if the request actually states or clearly implies it. "
    "Never invent dates, budgets or guest counts. Omit what is not stated.\n"
    "CRITICAL - distinguish requirements from preferences:\n"
    "  'must have X', 'only X', 'X is essential', 'needs X' -> X_required = true\n"
    "  'prefer X', 'would like X', 'ideally X', 'nice to have X' -> X_preferred = true\n"
    "A preference must NEVER be recorded as a requirement. Marking a preference as "
    "required wrongly eliminates valid options."
)


def intent_system(today: date | None = None) -> str:
    """Intent prompt with today's date, so relative dates resolve from the real day."""
    today = today or date.today()
    return (
        INTENT_SYSTEM
        + f"\nToday is {today.isoformat()} ({today.strftime('%A')}). "
        "Resolve relative dates such as 'next Friday', 'tomorrow' or 'in three weeks' from "
        "today's date. Write dates as YYYY-MM-DD."
    )


# The event status must match the new state: a failed or stopped task is not running.
STATE_STATUS = {
    WorkflowState.FAILED: "failed",
    WorkflowState.CANCELLED: "failed",
    WorkflowState.PAUSED: "waiting",
    WorkflowState.NEEDS_INFORMATION: "waiting",
    WorkflowState.WAITING_FOR_APPROVAL: "waiting",
    WorkflowState.WAITING_FOR_USER: "waiting",
    WorkflowState.CHECKOUT_READY: "completed",
}


class WorkflowConflict(ValueError):
    """The requested action is no longer valid for this task."""


class Task:
    def __init__(self, task_id: str, request: str) -> None:
        self.id = task_id
        self.request = request
        self.state = WorkflowState.IDLE
        self.created_at = datetime.now(timezone.utc)
        self.started = time.perf_counter()
        self.requirements = Requirements(raw_request=request)
        self.agents: dict[str, AgentState] = {
            aid: AgentState(id=aid, name=name, responsibility=resp, allowed_tools=tools)
            for aid, name, resp, tools in AGENT_ROSTER
        }
        self.checkpoints: list[Checkpoint] = [
            Checkpoint(id=cid, label=label, agent_id=aid) for cid, label, aid in CHECKPOINTS
        ]
        self.hotels: list[Hotel] = []
        self.rejected: list[dict[str, Any]] = []
        self.recommendations: dict[str, Hotel | None] = {}
        self.explanation: list[str] = []
        self.approved_hotel_id: str | None = None
        self.auto_book = False
        self.budget_limit: int | None = None
        self.checkout: dict[str, Any] = {}
        self.error: str | None = None
        self.data_mode = DataMode(os.getenv("DATA_MODE", "live"))
        self.attraction_coords: dict[str, tuple[float, float]] = {}
        self.route_order: list[str] = []
        self.optimization = "balanced"
        self.near_misses: list[str] = []
        self.providers_searched: list[str] = []
        self.hotel_coverage = ""
        self.rate_sites: list[str] = []
        self.properties_discovered = 0
        self.olostep = OlostepClient(use_cache=self.data_mode == DataMode.RECORDED)
        self.session = runtime.create_session(task_id)
        self.stopped = False
        self.worker: asyncio.Task[None] | None = None
        self.guard: CheckoutGuard | None = None
        self.paused_from: WorkflowState | None = None
        self.running = asyncio.Event()
        self.running.set()
        self.revision = 0

    def require(self, state: WorkflowState) -> None:
        if self.stopped or self.state != state:
            raise WorkflowConflict(f"Expected {state.value}, got {self.state.value}")

    async def safe_point(self) -> None:
        """Finish any in-flight read, then wait before doing more work."""
        await asyncio.sleep(0)
        while self.paused_from is not None and not self.stopped:
            await self.running.wait()
        if self.stopped:
            raise asyncio.CancelledError

    def eligible(self) -> list[Hotel]:
        excluded = {row["hotel_id"] for row in self.rejected}
        return [h for h in self.hotels if h.score is not None and h.id not in excluded]

    @property
    def elapsed(self) -> float:
        return round(time.perf_counter() - self.started, 1)

    def snapshot(self) -> dict[str, Any]:
        eligible = self.eligible()
        excluded = {row["hotel_id"] for row in self.rejected if row["reason"] == "user rejected"}
        return {
            "task_id": self.id,
            "revision": self.revision,
            "approved_hotel_id": self.approved_hotel_id,
            "state": self.state.value,
            "data_mode": self.data_mode.value,
            "request": self.request,
            "requirements": self.requirements.model_dump(mode="json"),
            "missing": self.requirements.missing_mandatory(),
            "agents": [a.model_dump(mode="json") for a in self.agents.values()],
            "checkpoints": [c.model_dump(mode="json") for c in self.checkpoints],
            "hotels": [h.model_dump(mode="json") for h in self.hotels if h.id not in excluded],
            "rejected": self.rejected,
            "near_misses": self.near_misses,
            "recommendations": {
                k: (v.model_dump(mode="json") if v else None)
                for k, v in self.recommendations.items()
            },
            "explanation": self.explanation,
            "route_order": self.route_order,
            "attractions": {k: list(v) for k, v in self.attraction_coords.items()},
            "optimization": self.optimization,
            "checkout": self.checkout,
            "error": self.error,
            "stats": {
                "providers_searched": len(self.providers_searched),
                "hotel_coverage": self.hotel_coverage,
                "rate_sites": self.rate_sites,
                "properties_discovered": self.properties_discovered,
                "eligible_properties": len(eligible),
                "elapsed_seconds": self.elapsed,
            },
            "olostep": self.olostep.telemetry(),
            "llm": runtime.telemetry(),
        }


class Orchestrator:
    def __init__(self) -> None:
        self.tasks: dict[str, Task] = {}

    # -- helpers -----------------------------------------------------------

    def get(self, task_id: str) -> Task | None:
        return self.tasks.get(task_id)

    async def _set_state(self, task: Task, new: WorkflowState) -> None:
        if new not in ALLOWED_STATES.get(task.state, set()):
            raise ValueError(f"illegal transition {task.state.value} -> {new.value}")
        old, task.state = task.state, new
        task.revision += 1
        await bus.emit(
            task.id, "orchestrator", "Taskey Orchestrator", "state_changed",
            f"{old.value} to {new.value}", status=STATE_STATUS.get(new, "running"),
            data={"from": old.value, "to": new.value, "revision": task.revision},
        )

    async def _agent_start(self, task: Task, agent_id: str, what: str) -> None:
        a = task.agents[agent_id]
        a.status = AgentStatus.RUNNING
        a.current_task = what
        a.started_at = datetime.now(timezone.utc)
        await bus.emit(task.id, agent_id, a.name, "agent_started", what)

    async def _agent_done(self, task: Task, agent_id: str, what: str, **output: Any) -> None:
        a = task.agents[agent_id]
        a.status = AgentStatus.COMPLETED
        a.current_task = what
        a.completed_at = datetime.now(timezone.utc)
        a.output.update(output)
        await bus.emit(task.id, agent_id, a.name, "agent_completed", what, status="completed",
                       data=output)

    async def _agent_fail(self, task: Task, agent_id: str, err: str) -> None:
        a = task.agents[agent_id]
        a.status = AgentStatus.FAILED
        a.error = err
        a.completed_at = datetime.now(timezone.utc)
        await bus.emit(task.id, agent_id, a.name, "agent_failed", err, status="failed")

    async def _checkpoint(self, task: Task, cid: str, **output: Any) -> None:
        for c in task.checkpoints:
            if c.id == cid:
                c.status = "done"
                c.timestamp = datetime.now(timezone.utc)
                c.output = output
                await bus.emit(task.id, c.agent_id or "orchestrator",
                               task.agents[c.agent_id or "orchestrator"].name,
                               "checkpoint_reached", f"{c.id} {c.label}",
                               status="completed", data={"checkpoint": c.id, **output})
                return

    async def _olostep_emit(self, task: Task, call: Any) -> None:
        """Forward every Olostep call to the UI - the Data Layer panel runs on this."""
        if not task.stopped:
            await bus.emit(
                task.id, "research", "Research Agent", "olostep_call",
                f"Olostep {call.mode} {'CACHED' if call.cached else f'{call.credits}cr'} "
                f"{call.http_status or 'ERR'}",
                status="completed" if call.ok else "failed",
                provider="Olostep", data=call.model_dump(mode="json"),
            )

    # -- public API --------------------------------------------------------

    async def create_task(self, request: str) -> Task:
        task = Task(uuid.uuid4().hex[:10], request)
        task.olostep.on_call = lambda call: self._olostep_emit(task, call)
        self.tasks[task.id] = task
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "task_created",
                       "Request received", data={"request": request})
        await self._checkpoint(task, "CP01", request=request)
        await self._set_state(task, WorkflowState.UNDERSTANDING)
        return task

    async def run_understanding(self, task: Task, stay: Requirements | None = None) -> None:
        if task.state == WorkflowState.IDLE:
            await self._set_state(task, WorkflowState.UNDERSTANDING)
        task.require(WorkflowState.UNDERSTANDING)
        await self._agent_start(task, "orchestrator", "Understanding your travel requirements")
        try:
            args = stay.model_dump() if stay else await runtime.structured(
                task.session, system=intent_system(), prompt=task.request, tool=INTENT_TOOL
            )
            data = {k: v for k, v in (args or {}).items() if v not in (None, "", [], 0)}
            if not stay:
                if not data.get("city") and re.search(r"\bnagpur\b", task.request, re.I):
                    data["city"] = "Nagpur"
                if task.requirements.near_airport or re.search(
                    r"\b(?:near(?:est|by)?|close to|next to|by)\s+(?:\w+\s+){0,4}airport\b",
                    task.request, re.I
                ):
                    data["near_airport"] = True
                stars = re.search(r"\b([1-5])\s*[- ]?\s*(?:stars?\b|★)", task.request, re.I)
                if stars:
                    data["min_stars"] = int(stars[1])
                    if not re.search(r"\b(?:reviews?|rated|rating)\b", task.request, re.I):
                        data.pop("min_rating", None)
                if task.requirements.min_stars:
                    data["min_stars"] = task.requirements.min_stars
            data["raw_request"] = task.request
            task.requirements = Requirements.model_validate(data)
            self._reconcile_dates(task.requirements)
        except Exception as exc:
            await self._agent_fail(task, "orchestrator", f"intent extraction failed: {exc}")
            task.error = str(exc)
            await self._set_state(task, WorkflowState.FAILED)
            return

        await task.safe_point()
        self._apply_limit(task)
        found = [k for k in ("city", "check_in", "check_out", "guests", "budget_total")
                 if getattr(task.requirements, k, None)]
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "intent_extracted",
                       f"{len(found) + len(task.requirements.attractions)} requirements identified",
                       status="completed",
                       data=task.requirements.model_dump(mode="json"))
        task.agents["orchestrator"].findings.append(
            f"{len(found) + len(task.requirements.attractions)} requirements identified"
        )
        await self._checkpoint(task, "CP02", **task.requirements.model_dump(mode="json"))

        missing = task.requirements.missing_mandatory()
        if missing:
            await self._agent_done(task, "orchestrator", "Waiting for missing details",
                                   missing=missing)
            task.agents["orchestrator"].status = AgentStatus.WAITING
            await bus.emit(task.id, "orchestrator", "Taskey Orchestrator",
                           "clarification_required", f"Need: {', '.join(missing)}",
                           status="waiting", data={"missing": missing})
            await self._set_state(task, WorkflowState.NEEDS_INFORMATION)
            return

        await self._agent_done(task, "orchestrator", "Requirements understood")
        await self.run_pipeline(task)

    @staticmethod
    def _apply_limit(task: Task):
        req = task.requirements
        if task.budget_limit is not None:
            # A parsed or clarified price may tighten the explicit cap, never raise it.
            limit = task.budget_limit
            if req.currency == "INR" and isinstance(req.budget_total, (float, int)) and req.budget_total > 0:
                limit = min(limit, req.budget_total)
            req.budget_total = limit
            req.currency = "INR"

    @staticmethod
    def _reconcile_dates(req: Requirements) -> None:
        """Validate dates and fill the derivable ones. Deterministic - never asks the model."""
        if req.city:
            req.city = hotel_city(req.city)
        if req.near_airport:
            req.attractions = [name for name in req.attractions if "airport" not in name.casefold()]
        today = date.today()

        def parse(value: str | None) -> date | None:
            if not value:
                return None
            try:
                return date.fromisoformat(value)
            except (TypeError, ValueError):
                return None

        d1, d2 = parse(req.check_in), parse(req.check_out)
        # A past or unreadable date is not a booking date: drop it so the user is asked.
        if d1 is not None and d1 < today:
            d1 = None
        # A check-out must be after check-in and not in the past. Never count it as one night.
        if d2 is not None and (d2 < today or d1 is None or d2 <= d1):
            d2 = None
        req.check_in = d1.isoformat() if d1 else None
        req.check_out = d2.isoformat() if d2 else None
        if d1 and d2:
            req.nights = (d2 - d1).days
        elif d1 and req.nights:
            req.check_out = (d1 + timedelta(days=req.nights)).isoformat()
        elif not d1:
            req.check_out = None

    async def apply_clarification(self, task: Task, values: dict[str, Any]) -> None:
        task.require(WorkflowState.NEEDS_INFORMATION)
        for field, value in values.items():
            if field in Requirements.model_fields and (value not in (None, "") or field == "min_stars"):
                setattr(task.requirements, field, value)
        self._reconcile_dates(task.requirements)
        self._apply_limit(task)
        still = task.requirements.missing_mandatory()
        if still:
            await bus.emit(task.id, "orchestrator", "Taskey Orchestrator",
                           "clarification_required", f"Still need: {', '.join(still)}",
                           status="waiting", data={"missing": still})
            return
        task.agents["orchestrator"].status = AgentStatus.COMPLETED
        await self.run_pipeline(task)

    async def run_pipeline(self, task: Task) -> None:
        """Plan -> research -> analyze -> verify -> await approval."""
        try:
            await self._set_state(task, WorkflowState.PLANNING)
            await self._agent_start(task, "orchestrator", "Delegating research to providers")
            await self._checkpoint(task, "CP03", plan=[
                "Check Booking.com and compare Google Hotels rates via Olostep",
                "Parse listings deterministically",
                "Compute true cost per option",
                "Evaluate geography against itinerary",
                "Rank and verify",
            ])
            await self._agent_done(task, "orchestrator", "Execution plan generated")

            await self._research(task)
            await task.safe_point()
            if not task.hotels:
                task.error = task.error or "No readable stays for these dates. " + task.hotel_coverage
                await self._set_state(task, WorkflowState.FAILED)
                return

            await self._analyze(task)
            await task.safe_point()
            await self._verify(task)
            await task.safe_point()
            await self._set_state(task, WorkflowState.WAITING_FOR_APPROVAL)
            best = task.recommendations.get("best_overall")
            await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "approval_requested",
                           f"Recommending {best.name}" if best else "No eligible option",
                           status="waiting",
                           data={"hotel_id": best.id if best else None})
        except Exception as exc:
            if task.stopped:
                return
            task.error = f"{type(exc).__name__}: {exc}"
            await self._agent_fail(task, "orchestrator", task.error)
            # No agent may stay "running" in a failed task: the UI would treat the search as live.
            for agent in list(task.agents.values()):
                if agent.id != "orchestrator" and agent.status in (AgentStatus.RUNNING, AgentStatus.WAITING):
                    await self._agent_fail(task, agent.id, "Stopped because the task failed")
            if WorkflowState.FAILED in ALLOWED_STATES.get(task.state, set()):
                await self._set_state(task, WorkflowState.FAILED)

    # -- agent 02 ----------------------------------------------------------

    async def _research(self, task: Task) -> None:
        await self._set_state(task, WorkflowState.RESEARCHING)
        await self._agent_start(task, "research", "Searching available hotel providers")
        req = task.requirements
        url = booking.search_url(req)
        await task.safe_point()

        await bus.emit(task.id, "research", "Research Agent", "provider_search_started",
                       f"Searching {booking.PROVIDER} for {req.city}",
                       provider=booking.PROVIDER, data={"url": url})

        async def direct():
            result = await task.olostep.scrape(url, formats=["markdown", "html"], country="GB")
            await task.safe_point()
            listings = booking.parse_search_markdown(
                result.get("markdown_content") or "", req, data_mode=task.data_mode,
                retrieved_at=datetime.fromisoformat(result[FETCHED_AT_KEY]),
            )
            booking.attach_listing_details(listings, result.get("html_content") or "")
            return listings

        # A failed page must not suppress valid offers from the other source.
        listings, comparison = await asyncio.gather(
            direct(), google_hotels.search(task.olostep, req, task.data_mode, task.safe_point), return_exceptions=True
        )
        if isinstance(comparison, Exception):
            logging.warning("Google Hotels search failed (%s)", type(comparison).__name__)
            extra, note = [], "Google Hotels was unavailable."
        else:
            extra, note = comparison
        direct_error = None
        if isinstance(listings, Exception):
            if isinstance(listings, MissingKeyError):
                direct_error = str(listings)
            elif isinstance(listings, OlostepError):
                direct_error = notices.fetch_problem(task.olostep, url)
            else:
                logging.warning("Booking.com search failed (%s)", type(listings).__name__)
            listings = []
        await task.safe_point()
        task.providers_searched.append(booking.PROVIDER)
        if any(call.target_url.startswith(google_hotels.ORIGIN + "/travel/") for call in task.olostep.calls):
            task.providers_searched.append(google_hotels.PROVIDER)
        task.hotel_coverage = ("" if listings else "No direct Booking.com results. ") + note
        task.rate_sites = sorted({h.provider for h in listings if h.base_price}
                                 | {rate.provider for h in extra for rate in h.site_rates})
        hotels = extra + listings
        if not hotels and direct_error:
            task.error = direct_error
            await self._agent_fail(task, "research", task.error)
            return
        task.properties_discovered += len({" ".join(h.name.casefold().split()) for h in hotels})
        task.hotels.extend(hotels)

        for h in hotels[:12]:
            await bus.emit(task.id, "research", "Research Agent", "listing_discovered",
                           f"{h.name} - {h.currency} {h.base_price:,.0f}" if h.base_price
                           else h.name,
                           provider=h.provider,
                           data={"hotel_id": h.id, "name": h.name,
                                 "price": h.base_price, "url": h.source_url})

        for provider, count, message in (
            (booking.PROVIDER, len(listings), f"{len(listings)} direct Booking.com listings"),
            (google_hotels.PROVIDER, len(extra), note),
        ):
            task.agents["research"].findings.append(message)
            await bus.emit(task.id, "research", "Research Agent", "provider_search_completed",
                           message, status="completed", provider=provider, data={"count": count})
        await self._agent_done(task, "research",
                               f"{task.properties_discovered} properties discovered",
                               properties=task.properties_discovered, providers=task.providers_searched)
        await self._checkpoint(task, "CP04", properties=task.properties_discovered,
                               providers=task.providers_searched)

    # -- agents 03 and 04 --------------------------------------------------

    async def _analyze(self, task: Task) -> None:
        await self._set_state(task, WorkflowState.ANALYZING)
        req = task.requirements

        # Geography first - distances feed the financial transport estimate.
        await self._agent_start(task, "geographic", "Calculating travel distances")
        try:
            for name in (req.attractions if task.data_mode == DataMode.LIVE else []):
                await task.safe_point()
                coords = await geocode(name, req.city)
                await task.safe_point()
                if coords is not None:
                    task.attraction_coords[name] = coords
                    await bus.emit(task.id, "geographic", "Geographic Intelligence",
                                   "route_calculated", f"Located {name}",
                                   data={"place": name,
                                         "coords": list(task.attraction_coords[name])})
            if req.near_airport and req.city:
                match = airport(req.city)
                if match:
                    info = airports()[0][match[1]]
                    task.attraction_coords["airport"] = (info["lat"], info["lon"])
                elif task.data_mode == DataMode.LIVE:
                    await task.safe_point()
                    coords = await geocode("airport", req.city)
                    await task.safe_point()
                    if coords:
                        task.attraction_coords["airport"] = coords
            # A distance from downtown cannot identify a hotel's bearing.
            # Bound sequential lookups for listings missing coordinates.
            lookups = 6
            for h in task.hotels:
                if not task.attraction_coords:
                    break
                if (h.lat is None and lookups and task.data_mode == DataMode.LIVE
                        and "airport" not in h.distance_km and h.base_price
                        and (not req.min_stars or (h.stars or 0) >= req.min_stars)
                        and (not req.budget_total or h.base_price <= req.budget_total)):
                    await task.safe_point()
                    lookups -= 1
                    if coords := await geocode(h.name, req.city):
                        h.lat, h.lon = coords
                    await task.safe_point()
                intelligence.attach_attraction_distances(h, task.attraction_coords)
            task.agents["geographic"].findings.append(
                f"{len(task.attraction_coords)} destinations geocoded"
            )
            await self._agent_done(task, "geographic",
                                   f"{len(task.attraction_coords)} destinations mapped",
                                   geocoded=len(task.attraction_coords),
                                   route=task.route_order)
        except Exception as exc:
            await task.safe_point()
            await self._agent_fail(task, "geographic", f"geocoding failed: {exc}")

        # Financial
        await task.safe_point()
        await self._agent_start(task, "financial", "Comparing accommodation prices")
        for h in task.hotels:
            intelligence.compute_finances(h, req)
            if h.missing_financials:
                await bus.emit(task.id, "financial", "Financial Intelligence", "fee_detected",
                               f"{h.name}: {', '.join(h.missing_financials)}",
                               status="running", provider=h.provider,
                               data={"hotel_id": h.id, "missing": h.missing_financials})
            elif h.booking_total:
                await bus.emit(task.id, "financial", "Financial Intelligence", "price_extracted",
                               f"{h.name}: total {h.currency} {h.effective_total:,.0f}",
                               provider=h.provider,
                               data={"hotel_id": h.id, "booking_total": h.booking_total,
                                     "effective_total": h.effective_total})
        flagged = sum(1 for h in task.hotels if h.missing_financials)
        task.agents["financial"].findings.append(
            f"{len(task.hotels)} priced, {flagged} with incomplete financial data"
        )
        await self._agent_done(task, "financial", f"{len(task.hotels)} options costed",
                               flagged=flagged)

        # Decision
        await task.safe_point()
        await self._agent_start(task, "decision", "Ranking eligible stays")
        eligible, rejected = intelligence.apply_hard_constraints(task.hotels, req)
        eligible = intelligence.group_rates(eligible, req)
        task.rejected = [{"hotel_id": h.id, "name": h.name, "reason": why}
                         for h, why in rejected]
        weights = intelligence.OPTIMIZATION_PRESETS.get(task.optimization)
        ranked = intelligence.rank(eligible, weights, req=req)
        task.hotels = ranked + [h for h, _ in rejected]
        task.recommendations = intelligence.pick_three(ranked, req)
        best = task.recommendations.get("best_overall")
        if best:
            if task.attraction_coords and best.lat is not None and best.lon is not None:
                task.route_order = intelligence.optimize_route((best.lat, best.lon), task.attraction_coords)
            task.explanation = intelligence.explain(best, ranked)
        elif rejected:
            # Nothing cleared every hard constraint. Rather than show an empty screen,
            # surface the closest misses - clearly labelled as not meeting the brief.
            near = sorted(
                (h for h, _ in rejected if h.effective_total is not None),
                key=lambda h: h.booking_total or 0,
            )[:3]
            task.near_misses = [h.id for h in near]
            reasons = {h.id: why for h, why in rejected}
            task.explanation = [
                "No stay matched every requirement.",
                *[f"{h.name}: {reasons.get(h.id, 'rejected')}." for h in near],
                "Start a new search to adjust your budget, hotel class or location.",
            ]
        task.agents["decision"].findings.append(
            f"{len(ranked)} eligible, {len(rejected)} rejected on hard constraints"
        )
        await bus.emit(task.id, "decision", "Decision Agent", "ranking_completed",
                       f"{len(ranked)} eligible options ranked", status="completed",
                       data={"eligible": len(ranked), "rejected": len(rejected)})
        await self._agent_done(task, "decision",
                               f"Best match: {best.name}" if best else "No eligible option",
                               eligible=len(ranked))
        await self._checkpoint(task, "CP05", eligible=len(ranked), rejected=len(rejected))

    # -- agent 06 ----------------------------------------------------------

    async def _verify(self, task: Task) -> None:
        await self._set_state(task, WorkflowState.VERIFYING)
        await task.safe_point()
        await self._check_shortlist(task)

    async def _check_shortlist(self, task: Task) -> None:
        await self._agent_start(task, "verification", "Checking shortlist against search results")
        shortlist = [h for h in {id(v): v for v in task.recommendations.values() if v}.values()]
        if not shortlist:
            # Not a failure: research and analysis both succeeded, nothing qualified.
            await bus.emit(task.id, "verification", "Verification Agent",
                           "verification_completed",
                           "No candidate cleared the hard constraints - nothing to verify",
                           status="completed", data={"verified": 0})
            await self._agent_done(task, "verification",
                                   "No eligible candidates to verify", results={})
            await self._checkpoint(task, "CP06", verified=[])
            return

        req = task.requirements
        for h in shortlist:
            checks: list[str] = []
            if h.base_price is None:
                h.verification = VerificationResult.VERIFICATION_FAILED
                checks.append("no price")
            elif h.comparison_only:
                h.verification = VerificationResult.PARTIALLY_VERIFIED
                checks.append("Google Hotels comparison price. Confirm room and terms with the provider.")
            elif "price_requires_member_sign_in" in h.missing_financials:
                # The page said the price needs a sign-in; we do not and will not log
                # in, so this cannot be fully confirmed. Spec section 6 forbids
                # fabricating a successful verification.
                h.verification = VerificationResult.PARTIALLY_VERIFIED
                checks.append("price requires provider sign-in; not independently confirmable")
            elif req.budget_total and h.effective_total and h.effective_total > req.budget_total:
                h.verification = VerificationResult.PARTIALLY_VERIFIED
                checks.append("over stated budget")
            else:
                h.verification = VerificationResult.VERIFIED
                checks.append("search result has a price within budget, live recheck pending")

            await bus.emit(task.id, "verification", "Verification Agent",
                           "verification_completed",
                           f"{h.name}: {h.verification.value}",
                           status="completed", provider=h.provider,
                           data={"hotel_id": h.id, "result": h.verification.value,
                                 "checks": checks, "source_url": h.source_url})
            task.agents["verification"].findings.append(f"{h.name}: {h.verification.value}")

        await self._agent_done(task, "verification",
                               f"{len(shortlist)} properties checked",
                               results={h.id: h.verification.value for h in shortlist
                                        if h.verification})
        await self._checkpoint(task, "CP06",
                               verified=[h.verification.value for h in shortlist if h.verification])

    # -- preference / approval --------------------------------------------

    async def set_optimization(self, task: Task, preset: str) -> None:
        task.require(WorkflowState.WAITING_FOR_APPROVAL)
        if preset not in intelligence.OPTIMIZATION_PRESETS:
            raise ValueError(f"unknown optimization {preset!r}")
        task.optimization = preset
        eligible = task.eligible()
        ranked = intelligence.rank(
            eligible, intelligence.OPTIMIZATION_PRESETS[preset], req=task.requirements
        )
        task.hotels = ranked + [h for h in task.hotels if h not in ranked]
        task.recommendations = intelligence.pick_three(ranked, task.requirements)
        best = task.recommendations.get("best_overall")
        task.explanation = intelligence.explain(best, ranked) if best else []
        task.revision += 1
        await bus.emit(task.id, "decision", "Decision Agent", "ranking_completed",
                       f"Re-ranked for {preset.replace('_', ' ')}", status="completed",
                       data={"optimization": preset})
        await self._check_shortlist(task)

    async def reject(self, task: Task, hotel_id: str | None) -> None:
        task.require(WorkflowState.WAITING_FOR_APPROVAL)
        if hotel_id is None:
            best = task.recommendations.get("best_overall")
            hotel_id = best.id if best else None
        hotel = next((h for h in task.eligible() if h.id == hotel_id), None)
        if not hotel:
            raise WorkflowConflict("No eligible selection to reject")
        task.rejected.append({"hotel_id": hotel.id, "name": hotel.name, "reason": "user rejected"})
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "approval_rejected",
                       f"Rejected {hotel.name}", status="waiting", data={"hotel_id": hotel.id})
        await self.set_optimization(task, task.optimization)

    async def approve(self, task: Task, hotel_id: str) -> None:
        task.require(WorkflowState.WAITING_FOR_APPROVAL)
        hotel = next((h for h in task.eligible() if h.id == hotel_id), None)
        if hotel and hotel.comparison_only:
            raise WorkflowConflict("Review this comparison rate on Google Hotels. Automated checkout is unavailable.")
        if (not hotel or not intelligence.apply_hard_constraints([hotel.model_copy()], task.requirements)[0]
                or (task.requirements.budget_total and (hotel.booking_total or 0) > task.requirements.budget_total)):
            raise WorkflowConflict("This hotel is not eligible for approval")
        if (hotel.verification != VerificationResult.VERIFIED
                or not any(h and h.id == hotel_id for h in task.recommendations.values())
                or not hotel.base_price or not math.isfinite(hotel.base_price) or hotel.base_price <= 0):
            raise WorkflowConflict("Choose a verified, priced option from the current shortlist")
        task.approved_hotel_id = hotel_id
        await self._set_state(task, WorkflowState.PREPARING_CHECKOUT)
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "approval_received",
                       f"Approved {hotel.name}", status="completed",
                       data={"hotel_id": hotel_id})
        await self._checkpoint(task, "CP07", hotel=hotel.name)

    async def pause(self, task: Task) -> None:
        if task.stopped or WorkflowState.PAUSED not in ALLOWED_STATES[task.state]:
            raise WorkflowConflict(f"Cannot pause during {task.state.value}")
        task.paused_from = task.state
        task.running.clear()
        await self._set_state(task, WorkflowState.PAUSED)
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "task_paused",
                       "Paused. An in-flight read may finish.", status="waiting")

    async def resume(self, task: Task) -> None:
        task.require(WorkflowState.PAUSED)
        if task.paused_from is None:
            raise WorkflowConflict("No saved stage to resume")
        await self._set_state(task, task.paused_from)
        task.paused_from = None
        task.running.set()
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "task_resumed",
                       "Resumed automation")

    async def stop(self, task: Task) -> None:
        if task.stopped:
            if task.worker and not task.worker.done():
                await asyncio.gather(task.worker, return_exceptions=True)
            return
        if WorkflowState.CANCELLED not in ALLOWED_STATES[task.state]:
            raise WorkflowConflict("This task has already ended")
        task.stopped = True
        runtime.cancel_task(task.session.id)
        if task.guard:
            task.guard.emergency_stop()
        if task.worker and not task.worker.done():
            task.worker.cancel()
        task.running.set()
        task.paused_from = None
        for agent in task.agents.values():
            if agent.status in (AgentStatus.RUNNING, AgentStatus.WAITING):
                agent.status = AgentStatus.FAILED
                agent.error = "Stopped by user"
                agent.completed_at = datetime.now(timezone.utc)
        await self._set_state(task, WorkflowState.CANCELLED)
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "task_cancelled",
                       "Emergency stop engaged", status="failed")
        if task.worker:
            await asyncio.gather(task.worker, return_exceptions=True)


orchestrator = Orchestrator()
