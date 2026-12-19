"""/api/checkout - real checkout runs, up to the provider's payment page.

Replaces the simulated wallet. Nothing here pays or books: the success state is
`at_payment`, with the provider's own window open for the traveller to pay in.
"""
from __future__ import annotations

import asyncio
import os
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from automation.browser import CheckoutPreparer, HandoffPreparer, sessions
from services import profile as profiles
from services.events import bus

router = APIRouter(prefix="/api/checkout")

RUNS: dict[str, dict[str, Any]] = {}
WORKERS: dict[str, asyncio.Task] = {}
GUARDS: dict[str, Any] = {}


class CheckoutRequest(BaseModel):
    kind: Literal["hotel", "flight", "train"]
    task_id: str | None = None
    hotel_id: str | None = None
    offer: dict[str, Any] | None = None


def headless() -> bool:
    return os.getenv("HEADLESS_BROWSER", "0") == "1"


def _emitter(checkout_id: str, provider: str, also: str | None = None):
    """Checkout events go to the checkout's own channel, and to the task's channel
    when the checkout came from a hotel task, so its tray shows them too."""
    async def emit(event_type: str, message: str, data: dict[str, Any]) -> None:
        if RUNS.get(checkout_id, {}).get("state") == "stopped":
            return
        for channel in filter(None, (checkout_id, also)):
            await bus.emit(channel, "checkout", "Checkout Agent", event_type, message,
                           provider=provider, data=data)
    return emit


async def _run(checkout_id: str, preparer: Any, also: str | None) -> dict[str, Any]:
    provider = (getattr(preparer, "provider", None)
                or getattr(getattr(preparer, "hotel", None), "provider", ""))
    emit = _emitter(checkout_id, provider, also)
    await emit("checkout_started", "Opening the provider's booking page", {"checkout_id": checkout_id})
    try:
        result = await preparer.run(headless=headless())
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        # A crash inside the driver must end the run visibly. Leaving the old
        # "running" entry would make the UI wait on a worker that no longer exists.
        result = {
            "checkout_id": checkout_id, "kind": RUNS.get(checkout_id, {}).get("kind", "hotel"),
            "state": "failed", "message": f"Checkout stopped: {type(exc).__name__}: {exc}",
            "error": f"{type(exc).__name__}: {exc}", "provider": provider,
            "quoted_price": None, "price_changed": False, "needs_manual_takeover": False,
            "filled_fields": [], "steps": [], "screenshots": [], "at_payment": False,
            "boundary_reached": False, "final_url": None, "url": None,
            "payment_submitted": False, "reservation_created": False,
        }
    if RUNS.get(checkout_id, {}).get("state") == "stopped":
        return RUNS[checkout_id]
    RUNS[checkout_id] = result
    event = {"at_payment": "checkout_at_payment", "needs_user": "checkout_needs_user"}.get(
        result["state"], "checkout_failed")
    await emit(event, result["message"], result)
    return result


def start_hotel(hotel: Any, req: Any, task_id: str | None = None) -> tuple[str, asyncio.Task]:
    """Start a Booking.com checkout for a hotel. Used by /api/checkout and by the
    existing task approval flow, so both behave identically."""
    profile = profiles.require()
    preparer = CheckoutPreparer(hotel, req, emit=None, profile=profile)  # type: ignore[arg-type]
    checkout_id = preparer.checkout_id
    preparer.emit = _emitter(checkout_id, hotel.provider, task_id)
    GUARDS[checkout_id] = preparer.guard
    RUNS[checkout_id] = {"checkout_id": checkout_id, "kind": "hotel", "state": "running",
                         "provider": hotel.provider, "message": "Opening Booking.com",
                         "task_id": task_id, "hotel_id": hotel.id,
                         "payment_submitted": False, "reservation_created": False,
                         "filled_fields": [], "steps": [], "screenshots": []}
    worker = asyncio.create_task(_run(checkout_id, preparer, task_id))
    WORKERS[checkout_id] = worker
    return checkout_id, worker


@router.post("")
async def create(body: CheckoutRequest) -> dict[str, Any]:
    if body.kind == "hotel":
        from workflows.orchestrator import orchestrator

        task = orchestrator.get(body.task_id or "")
        hotel = next((h for h in (task.hotels if task else []) if h.id == body.hotel_id), None)
        if task is None or hotel is None:
            raise HTTPException(404, "Unknown task or hotel.")
        checkout_id, _ = start_hotel(hotel, task.requirements, task.id)
        return {"checkout_id": checkout_id}

    profiles.require()  # same rule for every kind: no profile, no checkout
    if not body.offer:
        raise HTTPException(422, "offer is required for flights and trains")
    preparer = HandoffPreparer(body.kind, body.offer, emit=None)  # type: ignore[arg-type]
    if preparer.target() is None:
        raise HTTPException(422, "This option has no trusted booking link.")
    checkout_id = preparer.checkout_id
    preparer.emit = _emitter(checkout_id, preparer.provider)
    GUARDS[checkout_id] = preparer.guard
    RUNS[checkout_id] = {"checkout_id": checkout_id, "kind": body.kind, "state": "running",
                         "provider": preparer.provider, "message": f"Opening {preparer.provider}",
                         "payment_submitted": False, "reservation_created": False,
                         "filled_fields": [], "steps": [], "screenshots": []}
    WORKERS[checkout_id] = asyncio.create_task(_run(checkout_id, preparer, None))
    return {"checkout_id": checkout_id}


@router.get("/{checkout_id}")
async def read(checkout_id: str) -> dict[str, Any]:
    run = RUNS.get(checkout_id)
    if run is None:
        raise HTTPException(404, "Unknown checkout.")
    return run


async def stop_run(checkout_id: str) -> None:
    if guard := GUARDS.get(checkout_id):
        guard.emergency_stop()
    if (worker := WORKERS.get(checkout_id)) and not worker.done():
        worker.cancel()
    run = RUNS.setdefault(checkout_id, {"checkout_id": checkout_id})
    if run.get("state") == "stopped":
        return
    run.update(state="stopped", message="Stopped. Nothing was paid or booked.",
               payment_submitted=False, reservation_created=False)
    await bus.emit(checkout_id, "checkout", "Checkout Agent", "task_cancelled",
                   run["message"], status="failed", data={"checkout_id": checkout_id})


@router.post("/{checkout_id}/stop")
async def stop(checkout_id: str) -> dict[str, Any]:
    if checkout_id not in RUNS:
        raise HTTPException(404, "Unknown checkout.")
    await stop_run(checkout_id)
    # Leave the window for the user: they may want to finish manually.
    return {"state": "stopped"}


async def shutdown() -> None:
    for checkout_id, worker in list(WORKERS.items()):
        if not worker.done():
            await stop_run(checkout_id)
    await sessions.close_all()
