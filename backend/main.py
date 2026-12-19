"""Taskey backend. Run: python backend/main.py (or scripts/start.ps1)."""
from __future__ import annotations

import asyncio
import math
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

from paths import CACHE, DATA, DESKTOP

load_dotenv(DATA / ".env")

import uvicorn  # noqa: E402
from fastapi import APIRouter, FastAPI, HTTPException, WebSocket  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse  # noqa: E402
from pydantic import BaseModel, Field, SecretStr
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from providers.travel import Search, search, places
from services import updates, credentials, wallet  # noqa: E402

from automation.browser import CheckoutPreparer  # noqa: E402
from harness.runtime import runtime  # noqa: E402
from schemas.models import Requirements, WorkflowState  # noqa: E402
from services.events import bus  # noqa: E402
from services.olostep import OlostepClient  # noqa: E402
from services.summary import render_summary  # noqa: E402
from workflows.orchestrator import Task, WorkflowConflict, orchestrator  # noqa: E402


background_jobs: set[asyncio.Task] = set()


def start_job(coroutine):
    job = asyncio.create_task(coroutine)
    background_jobs.add(job)
    job.add_done_callback(background_jobs.discard)
    return job


@asynccontextmanager
async def lifespan(app: FastAPI):
    info = runtime.initialize_runtime()
    print(f"[atlas] runtime: {info.kind} | {info.provider_label}")
    print(f"[atlas] {info.detail}")
    if not OlostepClient().configured:
        print("[atlas] WARNING: OLOSTEP_API_KEY not set - research will fail loudly, "
              "not silently fabricate data.")
    try:
        yield
    finally:
        for task in orchestrator.tasks.values():
            if task.worker and not task.worker.done() and task.guard:
                task.guard.emergency_stop()
        jobs = list(background_jobs)
        for job in jobs:
            job.cancel()
        if jobs:
            await asyncio.wait(jobs, timeout=2)
        runtime.shutdown_runtime()


app = FastAPI(title="Taskey", version=updates.VERSION, lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if DESKTOP else ["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


def valid_origin(request):
    origin = request.headers.get("origin")
    if origin is None:
        return True
    return origin == "http://" + request.headers.get("host", "") or (
        not DESKTOP and origin in {"http://localhost:5173", "http://127.0.0.1:5173"}
    )


@app.middleware("http")
async def protect_local_app(request: Request, call_next):
    if not valid_origin(request) or (DESKTOP and request.headers.get("sec-fetch-site") == "cross-site"):
        return JSONResponse({"detail": "Local requests only"}, status_code=403)
    response = await call_next(request)
    if request.url.path == "/api/health":
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


app.include_router(wallet.router)
api = APIRouter(prefix="/api")


@app.exception_handler(WorkflowConflict)
async def conflict_handler(request, exc: WorkflowConflict):
    return JSONResponse(status_code=409, content={"detail": str(exc)})


class TaskRequest(BaseModel):
    min_stars: int | None = Field(default=None, ge=1, le=5, strict=True)
    near_airport: bool = False
    budget_total: int | None = Field(default=None, gt=0, strict=True)
    auto_book: bool = False
    request: str


class ApproveRequest(BaseModel):
    hotel_id: str


class PreferenceRequest(BaseModel):
    optimization: str


class DataModeRequest(BaseModel):
    mode: str


def _task_or_404(task_id: str):
    task = orchestrator.get(task_id)
    if task is None:
        raise HTTPException(404, f"unknown task {task_id}")
    return task


@api.get("/health")
async def health() -> dict[str, Any]:
    probe = OlostepClient()
    info = runtime.info or runtime.initialize_runtime()
    return {
        "status": "online",
        "version": updates.VERSION,
        "desktop": DESKTOP,
        "runtime": info.__dict__,
        "olostep": {
            "configured": probe.configured,
            "credits_used": 0,
            "credits_remaining": probe.credits_remaining,
        },
        "data_mode": os.getenv("DATA_MODE", "live"),
        "providers": [
            {"name": "Booking.com", "status": "ready"},
            {"name": "Google Hotels", "status": "ready"},
            {"name": "ixigo", "status": "ready"},
            {"name": "Google Maps", "status": "ready"},
        ],
    }


class Credentials(BaseModel):
    key: SecretStr


@api.post("/key")
async def set_key(body: Credentials):
    key = body.key.get_secret_value().strip()
    await credentials.set_olostep(key)
    return {"configured": bool(key)}


@api.get("/places")
def suggest(q: str, flight: bool = False):
    return places(q.strip().casefold()[:90], flight)


@api.post("/search")
async def travel_search(body: Search):
    if body.category == "Hotels" and (OlostepClient().configured or os.getenv("DATA_MODE") == "recorded"):
        task = await orchestrator.create_task(f"Hotel in {body.destination}, {body.day} to {body.until}")
        task.auto_book = body.auto_book
        task.worker = start_job(orchestrator.run_understanding(task, body.stay()))
        return {"task_id": task.id, "state": "UNDERSTANDING"}
    return await search(body)


@api.post("/task")
async def create_task(body: TaskRequest) -> dict[str, Any]:
    if not body.request.strip():
        raise HTTPException(400, "empty request")
    task = await orchestrator.create_task(body.request.strip())
    task.auto_book = body.auto_book
    task.budget_limit = body.budget_total
    task.requirements.min_stars = body.min_stars
    task.requirements.near_airport = body.near_airport
    task.worker = start_job(orchestrator.run_understanding(task))
    return {"task_id": task.id, "state": "UNDERSTANDING"}


@api.get("/task/{task_id}")
async def get_task(task_id: str) -> dict[str, Any]:
    return _task_or_404(task_id).snapshot()


@api.post("/task/{task_id}/clarify")
async def clarify(task_id: str, body: Requirements) -> dict[str, Any]:
    task = _task_or_404(task_id)
    task.require(WorkflowState.NEEDS_INFORMATION)
    if task.worker and not task.worker.done():
        raise WorkflowConflict("A clarification is already being processed")
    task.worker = start_job(orchestrator.apply_clarification(task, body.model_dump(exclude_unset=True)))
    return {"task_id": task.id, "state": task.state.value}


@api.post("/task/{task_id}/preference")
async def preference(task_id: str, body: PreferenceRequest) -> dict[str, Any]:
    task = _task_or_404(task_id)
    try:
        await orchestrator.set_optimization(task, body.optimization)
    except WorkflowConflict:
        raise
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return task.snapshot()


@api.post("/task/{task_id}/reject")
async def reject(task_id: str, body: ApproveRequest | None = None) -> dict[str, Any]:
    task = _task_or_404(task_id)
    await orchestrator.reject(task, body.hotel_id if body else None)
    return task.snapshot()


@api.post("/task/{task_id}/approve")
async def approve(task_id: str, body: ApproveRequest) -> dict[str, Any]:
    task = _task_or_404(task_id)
    await orchestrator.approve(task, body.hotel_id)
    task.worker = start_job(_prepare_checkout(task))
    return task.snapshot()


def _has_reviewable_quote(task: Task) -> bool:
    co = task.checkout
    quote = co.get("quoted_price")
    hotel = next((h for h in task.hotels if h.id == task.approved_hotel_id), None)
    return bool(
        hotel and not task.stopped and task.guard and task.guard.boundary_reached
        and task.guard.control_confirmed and not task.guard.emergency_stopped
        and co.get("boundary_reached") is True
        and co.get("hotel_id") == hotel.id and co.get("currency") == hotel.currency
        and co.get("provider") == hotel.provider and co.get("hotel_name") == hotel.name
        and not co.get("error") and not co.get("needs_manual_takeover")
        and co.get("payment_submitted") is False and co.get("reservation_created") is False
        and type(quote) in (int, float) and math.isfinite(quote) and quote > 0
        and co.get("recommended_price") == hotel.base_price
        and co.get("price_changed") is (quote != hotel.base_price)
    )


async def _finish_checkout(task: Task) -> None:
    if not _has_reviewable_quote(task) or (
        task.checkout["price_changed"] and not task.checkout.get("price_confirmed_by_user")
    ):
        raise WorkflowConflict("A confirmed quote and a safe stop are required")
    await orchestrator._set_state(task, WorkflowState.CHECKOUT_READY)
    await orchestrator._checkpoint(task, "CP08", hotel=task.checkout["hotel_name"], boundary=True)
    await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "checkout_ready",
                   "Your booking is ready for review", status="completed",
                   provider=task.checkout["provider"], data=task.checkout)


async def _prepare_checkout(task: Task) -> None:
    async def emit(event_type: str, message: str, data: dict[str, Any]) -> None:
        if not task.stopped:
            await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", event_type,
                           message, provider=hotel.provider, data=data)

    try:
        task.require(WorkflowState.PREPARING_CHECKOUT)
        hotel = next(h for h in task.hotels if h.id == task.approved_hotel_id)
        preparer = CheckoutPreparer(hotel, task.requirements, emit)
        task.guard = preparer.guard
        result = await preparer.run(headless=os.getenv("HEADLESS_BROWSER", "0") == "1")
        if task.stopped:
            return
        task.checkout = result
        if result.get("error"):
            raise RuntimeError(result["error"])
        if not _has_reviewable_quote(task):
            result["needs_manual_takeover"] = True
            message = "Could not confirm a safe boundary and a single quote. Review the provider page."
        elif result["price_changed"]:
            message = "The quote changed. Review the new price before continuing."
        else:
            await _finish_checkout(task)
            return
        await orchestrator._set_state(task, WorkflowState.WAITING_FOR_USER)
        await emit("task_paused", message, result)
    except Exception as exc:
        if not task.stopped:
            task.error = str(exc)
            await orchestrator._set_state(task, WorkflowState.FAILED)
            await orchestrator._agent_fail(task, "orchestrator", task.error)


@api.post("/task/{task_id}/confirm-price")
async def confirm_price(task_id: str) -> dict[str, Any]:
    task = _task_or_404(task_id)
    task.require(WorkflowState.WAITING_FOR_USER)
    co = task.checkout
    hotel = next((h for h in task.hotels if h.id == task.approved_hotel_id), None)
    limit = task.requirements.budget_total
    quote = co.get("quoted_price")
    if limit and (not hotel or hotel.effective_total is None or hotel.base_price is None
                  or type(quote) not in (int, float) or not math.isfinite(quote)
                  or quote + (hotel.effective_total - hotel.base_price) > limit):
        raise HTTPException(409, "Cannot confirm this price within the trip budget.")
    if not _has_reviewable_quote(task) or not task.checkout["price_changed"]:
        raise WorkflowConflict("There is no changed quote to confirm")
    task.checkout["price_confirmed_by_user"] = True
    await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "approval_received",
                   "Updated price accepted for review", status="completed",
                   data={"quoted_price": task.checkout["quoted_price"]})
    await _finish_checkout(task)
    return task.snapshot()


@api.post("/task/{task_id}/pause")
async def pause(task_id: str) -> dict[str, Any]:
    task = _task_or_404(task_id)
    await orchestrator.pause(task)
    return {**task.snapshot(), "paused": True}


@api.post("/task/{task_id}/resume")
async def resume(task_id: str) -> dict[str, Any]:
    task = _task_or_404(task_id)
    await orchestrator.resume(task)
    return {**task.snapshot(), "paused": False}


@api.post("/task/{task_id}/stop")
async def stop(task_id: str) -> dict[str, Any]:
    task = _task_or_404(task_id)
    await orchestrator.stop(task)
    return {**task.snapshot(), "stopped": True}


@api.post("/data-mode")
async def data_mode(body: DataModeRequest) -> dict[str, Any]:
    if body.mode not in ("live", "recorded"):
        raise HTTPException(400, "mode must be 'live' or 'recorded'")
    os.environ["DATA_MODE"] = body.mode
    return {"data_mode": body.mode}


SHOTS_DIR = (CACHE / "shots").resolve()


@api.get("/shots/{filename}")
async def shot(filename: str) -> FileResponse:
    """Serve a checkout screenshot. Resolved and confined to SHOTS_DIR so a crafted
    name like '../../.env' cannot read anything else off disk."""
    if not filename.endswith(".png"):
        raise HTTPException(404, "not found")
    path = (SHOTS_DIR / filename).resolve()
    if path.parent != SHOTS_DIR or not path.is_file():
        raise HTTPException(404, "not found")
    return FileResponse(path, media_type="image/png")


@api.get("/task/{task_id}/summary.html", response_class=HTMLResponse)
async def summary(task_id: str) -> HTMLResponse:
    task = _task_or_404(task_id)
    task.require(WorkflowState.CHECKOUT_READY)
    return HTMLResponse(render_summary(task))


app.include_router(api)
app.include_router(updates.router)


@app.websocket("/ws/{task_id}")
async def websocket_endpoint(websocket: WebSocket, task_id: str) -> None:
    if not valid_origin(websocket):
        await websocket.close()
        return
    await websocket.accept()
    queue = bus.subscribe(task_id)

    async def send_events():
        for event in bus.history(task_id):
            await websocket.send_json(event.model_dump(mode="json"))
        while True:
            event = await queue.get()
            await websocket.send_json(event.model_dump(mode="json"))

    async def wait_for_close():
        # A completed task can stay silent forever. Observe the disconnect
        # without waiting for another event to try sending.
        while True:
            await websocket.receive_text()

    tasks = [asyncio.create_task(send_events()), asyncio.create_task(wait_for_close())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for job in tasks:
            job.cancel()
        bus.unsubscribe(task_id, queue)
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
