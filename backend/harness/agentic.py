"""The agentic loop each goal runs through, and the episodic memory it learns from.

Stages, in order: understand -> recall -> plan -> act -> monitor -> evaluate ->
reflect -> remember. Each is updated only by something that really happens in the
run, so the run view never shows a stage as working when it is not.

Memory is a local file of past live goals (what was asked, which agent ran it, how it
ended and why). Before planning, similar past episodes are recalled and given to the
planner as reference notes; after a run, its episode is saved. Similarity is plain
shared-word overlap, and the notes say so - they inform, they never instruct.
"""
from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from typing import Any

from paths import CACHE

MEMORY_FILE = CACHE / "agent-memory.jsonl"
MAX_EPISODES = 200
_lock = threading.Lock()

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


def _episodes() -> list[dict[str, Any]]:
    try:
        lines = MEMORY_FILE.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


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
    lines = ["Notes from earlier similar goals on this PC, for reference only (check the screen; "
             "never repeat an action from them):"]
    for e in episodes:
        how = AGENT_LABEL.get(e.get("engine", ""), e.get("engine", ""))
        if e.get("outcome") == "achieved":
            lines.append(f"- \"{e['goal'][:90]}\" was achieved by the {how}.")
        else:
            lines.append(f"- \"{e['goal'][:90]}\" did not finish ({e.get('outcome')}): {e.get('why', '')[:140]}")
    return "\n".join(lines)


def remember(goal: str, engine: str, outcome: str, why: str, steps: int, seconds: float) -> None:
    episode = {"at": datetime.now(timezone.utc).isoformat(), "goal": goal[:300], "engine": engine,
               "outcome": outcome, "why": (why or "")[:200], "steps": steps, "seconds": round(seconds, 1)}
    with _lock:
        MEMORY_FILE.parent.mkdir(parents=True, exist_ok=True)
        kept = _episodes()[-(MAX_EPISODES - 1):]
        kept.append(episode)
        MEMORY_FILE.write_text("".join(json.dumps(e) + "\n" for e in kept), encoding="utf-8")
