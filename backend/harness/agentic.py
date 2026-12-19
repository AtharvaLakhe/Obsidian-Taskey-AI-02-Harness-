"""The agentic loop each goal runs through, and the episodic memory it learns from.

Stages, in order: understand -> recall -> plan -> act -> monitor -> evaluate ->
reflect -> remember. Each is updated only by something that really happens in the
run, so the run view never shows a stage as working when it is not.

Memory is a local file of past live goals (what was asked, which agent ran it, how it
ended and why). Before planning, similar past episodes are recalled and given to the
planner as structured outcomes. Raw history remains local, and after a run, its episode is saved. Similarity is plain
shared-word overlap, and the notes say so - they inform, they never instruct.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from typing import Any

from paths import CACHE
from services import credentials

MEMORY_FILE = CACHE / "agent-memory.jsonl"
MAX_EPISODES = 200
_lock = threading.RLock()
_PREFIX = b"Taskey-DPAPI-1\n"
_volatile: dict[Any, list[dict]] = {}
_MAX_BYTES = 2 * 1024 * 1024

STAGES = [
    ("understand", "Goal understanding", "Taskey router"),
    ("recall", "Memory retrieval", "Episodic memory"),
    ("plan", "Planning", "Gemini planner"),
    ("act", "Execute actions", "Agent tools"),
    ("monitor", "Environment monitoring", "Screen observer"),
    ("evaluate", "Result evaluation", "Goal achieved?"),
    ("reflect", "Self-reflection", "Recovery"),
    ("remember", "Memory update", "Episodic memory"),
]
AGENT_LABEL = {"desktop": "freefall desktop agent", "browser": "browser-harness agent",
               "email": "Email agent + freefall"}
STOPWORDS = {"the", "and", "then", "open", "with", "for", "from", "this", "that", "into", "after",
             "your", "you", "make", "please", "send", "about"}


def new_stages() -> dict[str, dict[str, Any]]:
    return {key: {"key": key, "label": label, "component": component, "status": "pending",
                  "detail": "", "at": None} for key, label, component in STAGES}


def set_stage(stages: dict[str, dict[str, Any]], key: str, status: str, detail: str = "",
              component: str | None = None) -> None:
    stage = stages[key]
    stage.update(status=status, at=datetime.now(timezone.utc).isoformat())
    if detail:
        stage["detail"] = detail[:240]
    if component:
        stage["component"] = component


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9@.]{3,}", text.lower()) if w not in STOPWORDS}


def _save(items: list[dict]) -> None:
    items = items[-MAX_EPISODES:]
    if not credentials.WINDOWS:
        _volatile[MEMORY_FILE] = items
        return
    payload = json.dumps(items, ensure_ascii=False).encode()
    if len(payload) > _MAX_BYTES - 4096:
        raise OSError("Memory file is too large.")
    credentials.protect_file(MEMORY_FILE, payload, _PREFIX)


def _episodes(*, migrate: bool = True) -> list[dict[str, Any]]:
    with _lock:
        if not credentials.WINDOWS:
            return list(_volatile.get(MEMORY_FILE, []))
        try:
            with MEMORY_FILE.open("rb") as file:
                raw = file.read(_MAX_BYTES + 1)
        except FileNotFoundError:
            return []
        if len(raw) > _MAX_BYTES:
            raise OSError("Memory file is too large.")
        if raw.startswith(_PREFIX):
            try:
                return json.loads(credentials.unprotect(raw[len(_PREFIX):]))
            except ValueError as exc:
                raise OSError("Unreadable memory file.") from exc
        # The old format is a sequence of JSON objects. Migrate only recognized records.
        out = []
        for line in raw.splitlines():
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except (ValueError, RecursionError) as exc:
                raise OSError("Incomplete history. Original preserved.") from exc
            if (isinstance(item, dict) and isinstance(item.get("goal"), str)
                    and item.get("engine") in tuple(AGENT_LABEL) and item.get("outcome") in ("achieved", "failed")):
                out.append({"goal": item["goal"][:300], "engine": item["engine"], "outcome": item["outcome"],
                            "at": str(item.get("at", ""))[:48]})
            else:
                raise OSError("Unrecognized memory record. Original preserved.")
        if migrate:
            _save(out)
        return out[-MAX_EPISODES:]


def recall(goal: str, limit: int = 3) -> list[dict[str, Any]]:
    """Past live goals that share enough words with this one, best match first."""
    want = _words(goal)
    if not want:
        return []
    scored = []
    for episode in _episodes():
        have = _words(episode.get("goal", ""))
        overlap = len(want & have) / len(want | have) if have else 0
        if overlap >= 0.3:
            scored.append((overlap, episode.get("at", ""), episode))
    scored.sort(key=lambda s: (s[0], s[1]), reverse=True)
    return [episode for _, _, episode in scored[:limit]]


def lessons(episodes: list[dict[str, Any]]) -> str:
    if not episodes:
        return ""
    lines = ["Notes from earlier similar goals on this PC, for reference only."]
    for e in episodes:
        agent = AGENT_LABEL.get(e["engine"], "agent")
        result = "succeeded" if e["outcome"] == "achieved" else "failed"
        lines.append(f"- A similar goal {result} using the {agent}.")
    return "\n".join(lines)


def remember(goal: str, engine: str, outcome: str, why: str, steps: int, seconds: float) -> None:
    episode = {"at": datetime.now(timezone.utc).isoformat(), "goal": goal[:300], "engine": engine,
               "outcome": outcome, "why": (why or "")[:200], "steps": steps, "seconds": round(seconds, 1)}
    with _lock:
        kept = _episodes(migrate=False)[-(MAX_EPISODES - 1):]
        kept.append(episode)
        _save(kept)
