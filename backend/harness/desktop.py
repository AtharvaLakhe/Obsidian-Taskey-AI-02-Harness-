"""Goal-driven desktop control - the harness.

The user states a goal; freefall (github.com/walidboulanouar/freefall, MIT) watches
the screen and drives the keyboard and mouse to reach it. Taskey runs freefall's CLI
as a subprocess, turns its step stream into events for the UI, and relays freefall's
safety confirmations to the user.

Rules this module keeps:
- Taskey never answers a confirmation by itself. Only the user's Approve writes "y".
  freefall treats any other answer, or 60 s of silence, as no.
- One goal at a time: there is one keyboard and one mouse.
- Dry-run is the default. Live needs the caller to ask for it explicitly.
- A "done" result is the model's own claim. It is reported as such, never upgraded
  to verified fact; freefall's own "unverified" status is passed through unchanged.

freefall lives in its own virtualenv (its dependencies are pinned exactly) and is
driven only through its command line, never imported.
"""
from __future__ import annotations

import asyncio
import os
import re
import subprocess
import sys
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from paths import CACHE, DESKTOP, ROOT
from services.events import bus

router = APIRouter(prefix="/api")

# Config and run logs live in the per-user data folder in both builds.
FREEFALL_HOME = Path(os.getenv("TASKEY_FREEFALL_HOME", CACHE))
# The installer ships a frozen freefall next to Taskey.exe; a source checkout uses
# the virtualenv from scripts/install_freefall.ps1.
FREEFALL_EXE = (
    Path(sys.executable).parent / "freefall" / "freefall.exe" if DESKTOP
    else FREEFALL_HOME / "freefall-venv" / "Scripts" / "freefall.exe"
)
FREEFALL_CONFIG = FREEFALL_HOME / "freefall.toml"
MODEL = os.getenv("TASKEY_DESKTOP_MODEL", "ollama:qwen3.5:4b")
CONFIRM_TIMEOUT_S = 60
MAX_RUNS = 20

CONFIG_TEXT = f"""# Written by Taskey. Everything local, confirmations on.
provider = "{MODEL}"
decider = "local"
grounder = ""
confirmations = true
drive_allowed = false
max_seconds = 180.0
"""

STAMP = re.compile(r"^\[\s*[\d.]+\]\s?")
CMD = re.compile(r"^cmd (\d+\.\d+)\s+(.*)$")
GATE = re.compile(r"^\s+gate: (allow|confirm|deny)\b(?:[^\[|]*)(?:\[([^\]]*)\])?")
POSTED = re.compile(r"^\s+(posted|would post): ")
NOT_RUN = re.compile(r"^\s+(DENIED|SKIPPED|REFUSED) (.*?): (.*)$")
TURN = re.compile(r"^turn (\d+):")
RESULT = re.compile(r"^result: (\w[\w ,]*?) after (\d+) turn\(s\), (\d+) command\(s\)(?:[:;] ?(.*))?$")
WHY = re.compile(r"^\s+why: (.*)$")
STOPPED = re.compile(r"^stopped: (.*)$")
CONFIRM = re.compile(r"\[confirm\] (.*?)  \((.*)\)\. Run it\? \[y/N\] $", re.S)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Step:
    id: str
    command: str
    gate: str = ""
    gate_reason: str = ""
    posted: bool = False
    outcome: str = ""  # "", "denied", "skipped", "refused"
    note: str = ""


@dataclass
class GoalRun:
    goal_id: str
    goal: str
    mode: str
    full_permission: bool = False
    state: str = "starting"
    turns: int = 0
    steps: list[Step] = field(default_factory=list)
    pending: list[Step] = field(default_factory=list)
    confirmation: dict[str, Any] | None = None
    result: str | None = None
    result_status: str | None = None
    error: str | None = None
    started_at: str = field(default_factory=_now)
    finished_at: str | None = None
    log: list[str] = field(default_factory=list)
    process: Any = None
    _confirm_seq: int = 0

    def snapshot(self, with_steps: bool = True) -> dict[str, Any]:
        data: dict[str, Any] = {
            "goal_id": self.goal_id, "goal": self.goal, "mode": self.mode,
            "full_permission": self.full_permission,
            "state": self.state, "model": MODEL, "turns": self.turns,
            "confirmation": self.confirmation, "result": self.result,
            "result_status": self.result_status, "error": self.error,
            "started_at": self.started_at, "finished_at": self.finished_at,
            "reported_by_model": self.result is not None,
        }
        if with_steps:
            data["steps"] = [s.__dict__ for s in self.steps]
        return data


RUNS: dict[str, GoalRun] = {}
_active: GoalRun | None = None
_lock = threading.Lock()
_loop: asyncio.AbstractEventLoop | None = None


def _emit(run: GoalRun, event: str, message: str, status: str = "running", **data: Any) -> None:
    """Thread-safe: freefall's output is read on a worker thread."""
    if _loop is None:
        return
    payload = {"goal_id": run.goal_id, **data}
    asyncio.run_coroutine_threadsafe(
        bus.emit(run.goal_id, "desktop", "Desktop Agent", event, message,
                 status=status, provider="freefall", data=payload),
        _loop,
    )


# ---------------------------------------------------------------------------
# Parsing freefall's stream
# ---------------------------------------------------------------------------

def _handle_line(run: GoalRun, raw: str) -> None:
    line = STAMP.sub("", raw.rstrip("\r\n"))
    if not line.strip():
        return
    run.log.append(line)
    if len(run.log) > 400:
        del run.log[:100]

    if m := TURN.match(line):
        run.turns = int(m[1])
        return
    if m := CMD.match(line):
        step = Step(id=m[1], command=m[2])
        run.steps.append(step)
        # freefall prints a cmd line as soon as the model writes it, but its
        # posted/gate lines only when it runs - often after later cmd lines. Results
        # therefore belong to the OLDEST unfinished command, never the newest.
        run.pending.append(step)
        if run.state == "starting":
            run.state = "running"
        return
    step = run.pending[0] if run.pending else None
    if step and POSTED.match(line):
        step.posted = line.lstrip().startswith("posted")
        return
    if step and (m := GATE.match(line)):
        step.gate = m[1]
        step.gate_reason = (m[2] or "").strip()
        run.pending.pop(0)
        _emit(run, "goal_step", f"{step.id} {step.command}", step=step.__dict__)
        return
    if m := NOT_RUN.match(line):
        # These lines name the command, so match it rather than assume the order.
        named = next((s for s in run.pending if s.command == m[2]), step)
        if named:
            named.outcome = m[1].lower()
            named.note = m[3]
            run.pending.remove(named)
            _emit(run, "goal_step", f"{m[1].title()}: {named.command}", step=named.__dict__)
        return
    if m := STOPPED.match(line):
        run.error = m[1]
        return
    if m := RESULT.match(line):
        run.result_status = m[1].strip()
        claimed = (m[4] or "").strip()
        claimed = re.sub(r"^model claimed: ", "", claimed)
        run.result = claimed or None
        return
    if run.result_status == "unverified" and (m := WHY.match(line)):
        run.error = m[1]


def _reader(run: GoalRun) -> None:
    """Read freefall's stdout in chunks. Confirmation prompts end without a newline,
    so they are detected in the partial buffer, not by line."""
    proc = run.process
    buffer = ""
    while True:
        chunk = proc.stdout.read(1)
        if not chunk:
            break
        buffer += chunk
        if chunk == "\n":
            _handle_line(run, buffer)
            buffer = ""
            continue
        if buffer.endswith("[y/N] ") and (m := CONFIRM.search(buffer)):
            run._confirm_seq += 1
            reason = m[2].strip()
            run.confirmation = {
                "id": run._confirm_seq, "action": m[1].strip(), "reason": reason,
                "step_id": run.pending[0].id if run.pending else None,
                # The first live run typed into the user's own restored note because
                # the target was unknown. Make that impossible to miss in the UI.
                "target_unknown": "unknown" in reason.lower(),
                "asked_at": _now(), "expires_in_s": CONFIRM_TIMEOUT_S,
            }
            run.state = "needs_confirmation"
            _emit(run, "goal_confirmation_required",
                  f"Approve? {run.confirmation['action']}", status="waiting",
                  confirmation=run.confirmation)
            buffer = ""
    if buffer.strip():
        _handle_line(run, buffer)
    proc.wait()
    for pipe in (proc.stdin, proc.stdout):
        try:
            if pipe:
                pipe.close()
        except OSError:
            pass
    _finish(run, proc.returncode)


def _finish(run: GoalRun, code: int | None) -> None:
    global _active
    run.confirmation = None
    run.finished_at = _now()
    if run.state == "stopped":
        _emit(run, "goal_stopped", "Stopped. Nothing further was sent to the desktop.",
              status="failed", snapshot=run.snapshot(with_steps=False))
    elif run.result_status in ("done", "ok", "ok, simulated"):
        run.state = "done"
        claim = run.result or "finished"
        prefix = "Dry run - nothing was done. " if run.mode == "dry-run" else ""
        _emit(run, "goal_done", f"{prefix}Taskey reports: {claim}", status="completed",
              snapshot=run.snapshot(with_steps=False))
    else:
        run.state = "failed"
        if not run.error:
            run.error = (f"freefall ended with '{run.result_status}'" if run.result_status
                         else f"freefall exited with code {code}")
            if not run.result_status and run.log:
                run.error += f": {run.log[-1][:200]}"
        _emit(run, "goal_failed", run.error, status="failed",
              snapshot=run.snapshot(with_steps=False))
    with _lock:
        if _active is run:
            _active = None


# ---------------------------------------------------------------------------
# Lifecycle
# ---------------------------------------------------------------------------

def freefall_command() -> list[str]:
    """The freefall executable. A function so tests can substitute a fake."""
    return [str(FREEFALL_EXE)]


def installed() -> bool:
    return Path(freefall_command()[0]).exists()


_version: str | None = None


def freefall_version() -> str | None:
    """Ask the executable itself - the installed app ships no freefall sources."""
    global _version
    if _version is None:
        try:
            out = subprocess.run([*freefall_command(), "--version"], capture_output=True, text=True,
                                 timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if m := re.search(r"(\d+\.\d+\.\d+)", out.stdout + out.stderr):
                _version = m[1]
        except (OSError, subprocess.SubprocessError):
            return None
    return _version


def ensure_config() -> None:
    FREEFALL_HOME.mkdir(parents=True, exist_ok=True)
    if not FREEFALL_CONFIG.exists() or FREEFALL_CONFIG.read_text(encoding="utf-8") != CONFIG_TEXT:
        FREEFALL_CONFIG.write_text(CONFIG_TEXT, encoding="utf-8")


def start(goal: str, mode: str, full_permission: bool = False) -> GoalRun:
    global _active, _loop
    if not installed():
        raise HTTPException(503, "freefall is not installed. Run scripts/install_freefall.ps1.")
    with _lock:
        if _active is not None and _active.state not in ("done", "failed", "stopped"):
            raise HTTPException(409, "Another goal is running. Stop it first - one desktop, one driver.")
        ensure_config()
        run = GoalRun(goal_id="g_" + uuid.uuid4().hex[:8], goal=goal, mode=mode,
                      full_permission=full_permission and mode == "live")
        args = [*freefall_command(), "run", "--config", str(FREEFALL_CONFIG),
                "--text", goal, "--runs-dir", str(FREEFALL_HOME / "freefall-runs")]
        if mode == "live":
            # The user's explicit Live click is the consent freefall's own prompt asks for.
            args += ["--live", "--yes-live"]
        if run.full_permission:
            # The user turned questions off. freefall still denies dangerous shell
            # text and still asks before entering credentials and before quit/close.
            args.append("--no-confirm")
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        run.process = subprocess.Popen(
            args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=0, env=env, cwd=str(ROOT),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        RUNS[run.goal_id] = run
        _active = run
        while len(RUNS) > MAX_RUNS:
            RUNS.pop(next(iter(RUNS)))
    _loop = asyncio.get_running_loop()
    _emit(run, "goal_started", f"{'Live' if mode == 'live' else 'Dry run'}: {goal}",
          snapshot=run.snapshot(with_steps=False))
    threading.Thread(target=_reader, args=(run,), daemon=True, name=f"freefall-{run.goal_id}").start()
    return run


def answer(run: GoalRun, approve: bool) -> None:
    if run.state != "needs_confirmation" or run.confirmation is None:
        raise HTTPException(409, "Nothing is waiting for your confirmation.")
    asked = datetime.fromisoformat(run.confirmation["asked_at"])
    if (datetime.now(timezone.utc) - asked).total_seconds() > CONFIRM_TIMEOUT_S:
        raise HTTPException(409, "That confirmation expired and counted as no.")
    action = run.confirmation["action"]
    run.confirmation = None
    run.state = "running"
    try:
        run.process.stdin.write("y\n" if approve else "n\n")
        run.process.stdin.flush()
    except (OSError, ValueError):  # ValueError: the pipe is already closed
        raise HTTPException(409, "The run has already ended.") from None
    _emit(run, "goal_confirmation_answered",
          f"{'Approved' if approve else 'Denied'}: {action}", approved=approve)


def stop(run: GoalRun) -> None:
    if run.state in ("done", "failed", "stopped"):
        return
    run.state = "stopped"
    run.confirmation = None
    proc = run.process
    try:
        if proc.stdin:
            proc.stdin.write("n\n")  # decline anything pending before it ends
            proc.stdin.flush()
    except (OSError, ValueError):
        pass
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()


def stop_all() -> None:
    for run in list(RUNS.values()):
        stop(run)


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------

class GoalRequest(BaseModel):
    goal: str = Field(min_length=3, max_length=500)
    mode: str = Field(default="dry-run", pattern="^(dry-run|live)$")
    full_permission: bool = False


class Answer(BaseModel):
    approve: bool


def _get(goal_id: str) -> GoalRun:
    run = RUNS.get(goal_id)
    if run is None:
        raise HTTPException(404, "Unknown goal.")
    return run


@router.post("/goal")
async def create_goal(body: GoalRequest) -> dict[str, Any]:
    run = start(body.goal.strip(), body.mode, body.full_permission)
    return {"goal_id": run.goal_id}


@router.get("/goal/{goal_id}")
async def read_goal(goal_id: str) -> dict[str, Any]:
    return _get(goal_id).snapshot()


@router.post("/goal/{goal_id}/confirm")
async def confirm_goal(goal_id: str, body: Answer) -> dict[str, Any]:
    run = _get(goal_id)
    answer(run, body.approve)
    return run.snapshot()


@router.post("/goal/{goal_id}/stop")
async def stop_goal(goal_id: str) -> dict[str, Any]:
    run = _get(goal_id)
    await asyncio.to_thread(stop, run)
    return run.snapshot()


@router.get("/goals")
async def list_goals() -> list[dict[str, Any]]:
    return [r.snapshot(with_steps=False) for r in reversed(list(RUNS.values()))]


@router.get("/harness")
async def harness_status() -> dict[str, Any]:
    notes: list[str] = []
    reachable = False
    if MODEL.startswith("ollama:"):
        try:
            async with httpx.AsyncClient(timeout=3) as client:
                tags = (await client.get("http://127.0.0.1:11434/api/tags")).json()
            name = MODEL.split(":", 1)[1]
            reachable = any(m.get("name") == name for m in tags.get("models", []))
            if not reachable:
                notes.append(f"Ollama is running but {name} is not pulled. Run: ollama pull {name}")
        except Exception:
            notes.append("Ollama is not running. Start it to use the desktop agent.")
    if MODEL == "ollama:qwen3.5:4b":
        notes.append("qwen3.5:4b is small for screen control and often picks the wrong step. "
                     "Use dry run first; a larger model is one setting away.")
    if sys.platform != "win32":
        notes.append("This build drives Windows desktops.")
    version = await asyncio.to_thread(freefall_version) if installed() else None
    if not installed():
        notes.append("freefall is not installed.")
    return {"available": FREEFALL_EXE.exists() and reachable, "freefall_version": version,
            "model": MODEL, "model_reachable": reachable, "notes": notes,
            "busy": _active is not None and _active.state not in ("done", "failed", "stopped")}
