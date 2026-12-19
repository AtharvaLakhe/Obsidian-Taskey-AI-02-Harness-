"""Taskey backend. Run: python backend/main.py (or scripts/start.ps1)."""
from __future__ import annotations

import asyncio
import hmac
import secrets
import re
import math
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import credentials  # noqa: E402

from paths import CACHE, DESKTOP

credentials.load_settings()

import uvicorn  # noqa: E402
from fastapi import APIRouter, FastAPI, HTTPException, WebSocket  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse  # noqa: E402
from pydantic import BaseModel, Field, SecretStr
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from services.local_session import ADDRESS, RequestSizeLimit
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
from providers.travel import Search, search, places
from services import updates, profile  # noqa: E402

from automation import checkout  # noqa: E402
from harness.runtime import runtime  # noqa: E402
from schemas.models import Requirements, WorkflowState  # noqa: E402
from services.events import bus  # noqa: E402
from services.olostep import OlostepClient, app_credits_used  # noqa: E402
from services.summary import render_summary  # noqa: E402
from workflows.orchestrator import ALLOWED_STATES, Task, WorkflowConflict, orchestrator  # noqa: E402
from workflows.trip import router as trip_router  # noqa: E402
from services.ask import router as ask_router  # noqa: E402
from harness import desktop  # noqa: E402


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
        await checkout.shutdown()
        await asyncio.to_thread(desktop.stop_all)
        jobs = list(background_jobs)
        for job in jobs:
            job.cancel()
        if jobs:
            await asyncio.wait(jobs, timeout=2)
        runtime.shutdown_runtime()


SESSION_TOKEN = secrets.token_urlsafe(32)
app = FastAPI(title="Taskey", version=updates.VERSION, lifespan=lifespan,
              docs_url=None if DESKTOP else "/docs", redoc_url=None if DESKTOP else "/redoc",
              openapi_url=None if DESKTOP else "/openapi.json")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if DESKTOP else ["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.add_middleware(RequestSizeLimit)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


def valid_origin(request):
    origin = request.headers.get("origin")
    if DESKTOP and request.headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
        return False
    if origin is None:
        return True
    return origin == "http://" + request.headers.get("host", "") or (
        not DESKTOP and origin in {"http://localhost:5173", "http://127.0.0.1:5173"}
    )


def valid_token(request) -> bool:
    token = request.headers.get("x-taskey-token") or request.query_params.get("t", "")
    return token.isascii() and hmac.compare_digest(token, SESSION_TOKEN)


@app.middleware("http")
async def protect_local_app(request: Request, call_next):
    path = request.url.path
    public = ((request.method == "GET" and path == "/api/health")
              or (request.method == "POST" and re.fullmatch(r"/api/desktop/[0-9a-fA-F-]{32,36}", path)))
    if not valid_origin(request):
        response = JSONResponse({"detail": "Local requests only"}, status_code=403)
    elif DESKTOP and path in {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}:
        response = JSONResponse({"detail": "Not found"}, status_code=404)
    elif DESKTOP and path.startswith("/api/") and not public and not valid_token(request):
        response = JSONResponse({"detail": "Reopen Taskey to start a private session."}, status_code=403)
    else:
        response = await call_next(request)
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Content-Type-Options"] = "nosniff"
    if "Content-Security-Policy" not in response.headers:
        response.headers["Content-Security-Policy"] = ("frame-ancestors 'none'; object-src 'none'; base-uri 'none'"
                                                        if not DESKTOP else
            "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; object-src 'none'; "
            "form-action 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob: https:; "
            "connect-src 'self' " + ADDRESS.replace("http:", "ws:")
        )
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request, exc):
    # Pydantic includes the rejected value and context by default, even for secrets.
    return JSONResponse({"detail": "Check the submitted fields and try again."}, status_code=422)


app.include_router(profile.router)
app.include_router(checkout.router)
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
            "credits_used": app_credits_used(),
            "credits_remaining": probe.credits_remaining,
        },
        "gemini": {"configured": bool(credentials.get("GEMINI_API_KEY"))},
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


@api.post("/gemini-key")
async def set_gemini_key(body: Credentials):
    key = body.key.get_secret_value().strip()
    await credentials.set_gemini(key)
    return {"configured": bool(key)}


@api.get("/places")
def suggest(q: str, flight: bool = False):
    return places(q.strip().casefold()[:90], flight)


@api.post("/search")
async def travel_search(body: Search):
    if body.category == "Hotels" and (OlostepClient().configured or os.getenv("DATA_MODE") == "recorded"):
        task = await orchestrator.create_task(f"Hotel in {body.destination}, {body.day} to {body.until}")
        task.auto_book = body.auto_book
        task.worker = start_job(_then_autobook(task, orchestrator.run_understanding(task, body.stay())))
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
    task.worker = start_job(_then_autobook(task, orchestrator.run_understanding(task)))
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
    task.worker = start_job(_then_autobook(
        task, orchestrator.apply_clarification(task, body.model_dump(exclude_unset=True))))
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


async def _then_autobook(task: Task, pipeline) -> None:
    """Run the search pipeline; with Auto-book on, go straight to real checkout for a
    direct Booking.com top pick. Comparison-only stays always wait for the user."""
    await pipeline
    if not task.auto_book or task.stopped or task.state is not WorkflowState.WAITING_FOR_APPROVAL:
        return
    best = task.recommendations.get("best_overall")
    if best is None or getattr(best, "comparison_only", False) or best.provider != "Booking.com":
        return
    if profile.load() is None:
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "approval_requested",
                       "Add your traveller details in Settings so Taskey can fill the booking form.",
                       status="waiting", data={"hotel_id": best.id, "profile_required": True})
        return
    await orchestrator.approve(task, best.id)
    await _prepare_checkout(task)


@api.post("/task/{task_id}/approve")
async def approve(task_id: str, body: ApproveRequest) -> dict[str, Any]:
    task = _task_or_404(task_id)
    profile.require()  # 409 profile_required before anything changes state
    await orchestrator.approve(task, body.hotel_id)
    task.worker = start_job(_prepare_checkout(task))
    return task.snapshot()


async def _checkout_ready(task: Task, result: dict[str, Any]) -> None:
    await orchestrator._set_state(task, WorkflowState.CHECKOUT_READY)
    await orchestrator._checkpoint(task, "CP08", hotel=result.get("hotel_name") or "", boundary=True)
    await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "checkout_ready",
                   result.get("message") or "Payment page reached. Finish payment in that window.",
                   status="completed", provider=result.get("provider"), data=result)


@api.post("/task/{task_id}/confirm-price")
async def confirm_price(task_id: str) -> dict[str, Any]:
    """Accept the live price found on the provider's payment page and finish checkout."""
    task = _task_or_404(task_id)
    task.require(WorkflowState.WAITING_FOR_USER)
    co = task.checkout
    quote = co.get("quoted_price")
    hotel = next((h for h in task.hotels if h.id == task.approved_hotel_id), None)
    if (not co.get("price_changed") or co.get("needs_manual_takeover") or co.get("state") != "at_payment"
            or not task.guard or not task.guard.at_payment or task.guard.emergency_stopped
            or hotel is None or type(quote) not in (int, float)
            or not math.isfinite(quote) or quote <= 0):
        raise WorkflowConflict("There is no changed price waiting for confirmation")
    extra = (hotel.effective_total or 0) - (hotel.base_price or 0)
    limit = task.requirements.budget_total
    if limit and quote + extra > limit:
        raise HTTPException(409, "The new price is over your trip budget, so it cannot be confirmed.")
    co["price_confirmed_by_user"] = True
    await _checkout_ready(task, co)
    return task.snapshot()


async def _prepare_checkout(task: Task) -> None:
    """Real checkout for the approved hotel: Booking.com up to its payment page.

    at_payment  -> CHECKOUT_READY (the provider window is open; the traveller pays)
    needs_user  -> WAITING_FOR_USER (login, captcha, changed page, missing detail)
    failed      -> FAILED
    """
    try:
        task.require(WorkflowState.PREPARING_CHECKOUT)
        hotel = next(h for h in task.hotels if h.id == task.approved_hotel_id)
        checkout_id, worker = checkout.start_hotel(hotel, task.requirements, task.id)
        task.guard = checkout.GUARDS[checkout_id]
        task.checkout = {"checkout_id": checkout_id, "state": "running"}
        result = await worker
        if task.stopped:
            return
        task.checkout = result
        if result.get("error"):
            raise RuntimeError(result["error"])
        if result["state"] == "at_payment" and task.guard.at_payment and not task.guard.emergency_stopped:
            if result.get("price_changed") and not result.get("price_confirmed_by_user"):
                # The live total differs from research time: ask the user before calling
                # checkout ready. The browser stays open on the payment page.
                await orchestrator._set_state(task, WorkflowState.WAITING_FOR_USER)
                await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "task_paused",
                               "Booking.com now shows a different stay total. Review the new price before continuing.",
                               status="waiting", provider=result["provider"], data=result)
                return
            await _checkout_ready(task, result)
            return
        await orchestrator._set_state(task, WorkflowState.WAITING_FOR_USER)
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "task_paused",
                       result["message"], status="waiting", provider=result.get("provider"),
                       data=result)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        if not task.stopped:
            task.error = str(exc)
            await orchestrator._set_state(task, WorkflowState.FAILED)
            await orchestrator._agent_fail(task, "orchestrator", task.error)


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
    # Check before any side effect: a refused stop must not change the checkout run.
    if not task.stopped and WorkflowState.CANCELLED not in ALLOWED_STATES[task.state]:
        raise WorkflowConflict("This task has already ended")
    if not task.stopped and (checkout_id := (task.checkout or {}).get("checkout_id")):
        await checkout.stop_run(checkout_id)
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
    return HTMLResponse(render_summary(task), headers={
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:"
    })


app.include_router(api)
app.include_router(updates.router)
app.include_router(trip_router)
app.include_router(ask_router)
app.include_router(desktop.router)


@app.websocket("/ws/{task_id}")
async def websocket_endpoint(websocket: WebSocket, task_id: str) -> None:
    if not valid_origin(websocket) or (DESKTOP and not valid_token(websocket)):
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
