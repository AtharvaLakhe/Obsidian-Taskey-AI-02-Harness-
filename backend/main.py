"""Taskey backend. Run: python backend/main.py (or scripts/start.ps1)."""
from __future__ import annotations

import asyncio
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT.parent / ".env")

import uvicorn  # noqa: E402
from fastapi import APIRouter, FastAPI, HTTPException, WebSocket, WebSocketDisconnect  # noqa: E402
from fastapi.middleware.cors import CORSMiddleware  # noqa: E402
from fastapi.responses import FileResponse, HTMLResponse  # noqa: E402
from pydantic import BaseModel  # noqa: E402

from automation.browser import CheckoutPreparer  # noqa: E402
from harness.runtime import runtime  # noqa: E402
from schemas.models import WorkflowState  # noqa: E402
from services.events import bus  # noqa: E402
from services.olostep import OlostepClient  # noqa: E402
from services.summary import render_summary  # noqa: E402
from workflows.orchestrator import orchestrator  # noqa: E402


@asynccontextmanager
async def lifespan(app: FastAPI):
    info = runtime.initialize_runtime()
    print(f"[atlas] runtime: {info.kind} | {info.provider_label}")
    print(f"[atlas] {info.detail}")
    if not OlostepClient().configured:
        print("[atlas] WARNING: OLOSTEP_API_KEY not set - research will fail loudly, "
              "not silently fabricate data.")
    yield
    runtime.shutdown_runtime()


app = FastAPI(title="Taskey", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
api = APIRouter(prefix="/api")


class TaskRequest(BaseModel):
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
        "runtime": info.__dict__,
        "olostep": {
            "configured": probe.configured,
            "credits_used": 0,
            "credits_remaining": probe.credits_remaining,
        },
        "data_mode": os.getenv("DATA_MODE", "live"),
        "providers": [
            {"name": "Booking.com", "status": "ready"},
            {"name": "Hotels.com", "status": "ready"},
        ],
    }


@api.post("/task")
async def create_task(body: TaskRequest) -> dict[str, Any]:
    if not body.request.strip():
        raise HTTPException(400, "empty request")
    task = await orchestrator.create_task(body.request.strip())
    asyncio.create_task(orchestrator.run_understanding(task))
    return {"task_id": task.id, "state": task.state.value}


@api.get("/task/{task_id}")
async def get_task(task_id: str) -> dict[str, Any]:
    return _task_or_404(task_id).snapshot()


@api.post("/task/{task_id}/clarify")
async def clarify(task_id: str, body: dict[str, Any]) -> dict[str, Any]:
    task = _task_or_404(task_id)
    asyncio.create_task(orchestrator.apply_clarification(task, body))
    return {"task_id": task.id, "state": task.state.value}


@api.post("/task/{task_id}/preference")
async def preference(task_id: str, body: PreferenceRequest) -> dict[str, Any]:
    task = _task_or_404(task_id)
    try:
        await orchestrator.set_optimization(task, body.optimization)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    snap = task.snapshot()
    return {
        "hotels": snap["hotels"],
        "recommendations": snap["recommendations"],
        "explanation": snap["explanation"],
        "optimization": task.optimization,
    }


@api.post("/task/{task_id}/approve")
async def approve(task_id: str, body: ApproveRequest) -> dict[str, Any]:
    task = _task_or_404(task_id)
    if task.stopped:
        raise HTTPException(409, "task has been stopped; automation is disabled")
    try:
        await orchestrator.approve(task, body.hotel_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    asyncio.create_task(_prepare_checkout(task))
    return {"state": task.state.value}


async def _prepare_checkout(task) -> None:
    """CP16-CP20. Opens a real browser and stops at the commitment boundary."""
    hotel = next((h for h in task.hotels if h.id == task.approved_hotel_id), None)
    if hotel is None:
        return

    async def emit(event_type: str, message: str, data: dict[str, Any]) -> None:
        await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", event_type,
                       message, provider=hotel.provider, data=data)

    preparer = CheckoutPreparer(hotel, task.requirements, emit)
    headless = os.getenv("HEADLESS_BROWSER", "0") == "1"
    result = await preparer.run(headless=headless)

    task.checkout = result
    if result.get("error"):
        task.error = result["error"]
        try:
            await orchestrator._set_state(task, WorkflowState.FAILED)
        except ValueError:
            pass
        return

    if result.get("needs_manual_takeover") or not result.get("boundary_reached"):
        # Never report CHECKOUT_READY for a page we could not actually read.
        try:
            await orchestrator._set_state(task, WorkflowState.WAITING_FOR_USER)
        except ValueError:
            pass
        await emit("task_paused", "Provider page needs a human - open it to continue "
                                  "manually. Nothing was submitted.", result)
        return

    if result.get("price_changed"):
        # Spec section 19: pause and notify rather than proceeding on a stale price.
        try:
            await orchestrator._set_state(task, WorkflowState.WAITING_FOR_USER)
        except ValueError:
            pass
        await emit("task_paused", "Price changed on the provider page - your confirmation "
                                  "is needed before going further", result)
        return

    await orchestrator._checkpoint(task, "CP08", hotel=hotel.name,
                                   boundary=result.get("boundary_reached"))
    try:
        await orchestrator._set_state(task, WorkflowState.CHECKOUT_READY)
    except ValueError:
        pass
    await emit("checkout_ready", "Your booking is ready for review", result)


@api.post("/task/{task_id}/confirm-price")
async def confirm_price(task_id: str) -> dict[str, Any]:
    """The user accepts the price re-read on the provider page (spec section 19).

    Automation does not resume - the guard is already frozen at the commitment
    boundary. This only records the user's acknowledgement and completes preparation.
    """
    task = _task_or_404(task_id)
    if task.state is not WorkflowState.WAITING_FOR_USER:
        raise HTTPException(409, f"nothing to confirm in state {task.state.value}")
    if task.stopped:
        raise HTTPException(409, "task has been stopped; automation is disabled")
    co = task.checkout or {}
    hotel = next((h for h in task.hotels if h.id == task.approved_hotel_id), None)
    if co.get("needs_manual_takeover") or not co.get("boundary_reached"):
        raise HTTPException(409, "provider page was not read; open it to continue manually")
    co["price_confirmed_by_user"] = True
    await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "approval_received",
                   f"Price {co.get('currency', '')} {co.get('quoted_price') or 0:,.0f} "
                   "confirmed by user", status="completed",
                   provider=hotel.provider if hotel else None,
                   data={"quoted_price": co.get("quoted_price")})
    await orchestrator._checkpoint(task, "CP08", hotel=hotel.name if hotel else None,
                                   boundary=True, price_confirmed=True)
    await orchestrator._set_state(task, WorkflowState.CHECKOUT_READY)
    await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "checkout_ready",
                   "Your booking is ready for review", status="completed",
                   provider=hotel.provider if hotel else None, data=co)
    return {"state": task.state.value}


@api.post("/task/{task_id}/pause")
async def pause(task_id: str) -> dict[str, Any]:
    task = _task_or_404(task_id)
    runtime.cancel_task(task.session.id)
    await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "task_paused",
                   "Automation paused", status="waiting")
    return {"state": task.state.value, "paused": True}


@api.post("/task/{task_id}/resume")
async def resume(task_id: str) -> dict[str, Any]:
    task = _task_or_404(task_id)
    runtime.resume_task(task.session.id)
    return {"state": task.state.value, "paused": False}


@api.post("/task/{task_id}/stop")
async def stop(task_id: str) -> dict[str, Any]:
    """Emergency stop. Irreversible for this task."""
    task = _task_or_404(task_id)
    orchestrator.stop(task)
    await bus.emit(task.id, "orchestrator", "Taskey Orchestrator", "task_cancelled",
                   "Emergency stop - all automation disabled", status="failed")
    return {"state": task.state.value, "stopped": True}


@api.post("/data-mode")
async def data_mode(body: DataModeRequest) -> dict[str, Any]:
    if body.mode not in ("live", "recorded"):
        raise HTTPException(400, "mode must be 'live' or 'recorded'")
    os.environ["DATA_MODE"] = body.mode
    return {"data_mode": body.mode}


SHOTS_DIR = (ROOT.parent / ".cache" / "shots").resolve()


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
    return HTMLResponse(render_summary(task))


app.include_router(api)


@app.websocket("/ws/{task_id}")
async def websocket_endpoint(websocket: WebSocket, task_id: str) -> None:
    await websocket.accept()
    queue = bus.subscribe(task_id)
    try:
        # Replay history so a late client still renders the full timeline.
        for event in bus.history(task_id):
            await websocket.send_json(event.model_dump(mode="json"))
        while True:
            event = await queue.get()
            await websocket.send_json(event.model_dump(mode="json"))
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        bus.unsubscribe(task_id, queue)


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
