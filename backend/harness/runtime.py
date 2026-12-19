"""AgentRuntime - spec section 5, mapped onto what DSH 0.3.1 actually provides.

Honest scope statement, because spec section 29 forbids claiming untested
integrations work:

  DSH 0.3.1 (Python) gives us `chat` and `stream_chat` over an OpenAI-compatible
  endpoint, plus DeepSeek V4 safety guards (tool-call salvage, reasoning checks,
  usage/cache normalisation). It does NOT provide sessions, native subagents, MCP or
  plugin registration - those exist only in the TypeScript runtime.

  So `create_agent` / `delegate_task` are OUR orchestration on top of real DSH calls.
Travel and workflow LLM calls use DSH. General chat calls Gemini directly.

The model is a local Qwen3.5-4B served by Ollama. The harness is genuinely DSH; the
model is not a DeepSeek model, and the UI says so.
"""
from __future__ import annotations

import asyncio
import json
import os
from services import credentials
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from deepseek_harness import DeepSeekHarness

RuntimeKind = str  # "dsh" | "unavailable"


@dataclass
class RuntimeInfo:
    kind: RuntimeKind
    sdk_version: str
    model: str
    base_url: str
    provider_label: str
    genuine_dsh: bool
    detail: str


@dataclass
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Awaitable[Any]] | None = None

    def as_openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


@dataclass
class Session:
    id: str
    created_at: datetime
    history: list[dict[str, Any]] = field(default_factory=list)
    tokens_in: int = 0
    tokens_out: int = 0
    calls: int = 0


class AgentRuntime:
    """Application-level runtime. Operations named per spec section 5."""

    def __init__(self) -> None:
        self._harness: DeepSeekHarness | None = None
        self._sessions: dict[str, Session] = {}
        self._tools: dict[str, ToolSpec] = {}
        self._cancelled: set[str] = set()
        self.info: RuntimeInfo | None = None
        self.model = os.getenv("LOCAL_MODEL", "qwen3.5:4b")
        self.base_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434/v1")

    # -- lifecycle ---------------------------------------------------------

    def initialize_runtime(self) -> RuntimeInfo:
        import deepseek_harness

        try:
            self._harness = DeepSeekHarness(
                api_key=credentials.get("LOCAL_API_KEY") or "ollama",
                base_url=self.base_url,
                # Local models occasionally emit tool calls inside content; DSH's
                # salvage path recovers them instead of dropping the turn.
                salvage_tool_calls=True,
                warn_on_missing_reasoning=False,
            )
            self.info = RuntimeInfo(
                kind="dsh",
                sdk_version=getattr(deepseek_harness, "__version__", "0.3.1"),
                model=self.model,
                base_url=self.base_url,
                provider_label=f"DSH runtime | local {self.model}",
                genuine_dsh=True,
                detail=(
                    "DeepSeek Harness 0.3.1 Python SDK driving a local Ollama model. "
                    "Orchestration and delegation are implemented in the application "
                    "layer; the Python SDK does not provide native subagents."
                ),
            )
        except Exception as exc:
            self._harness = None
            self.info = RuntimeInfo(
                kind="unavailable",
                sdk_version=getattr(deepseek_harness, "__version__", "?"),
                model=self.model,
                base_url=self.base_url,
                provider_label="RUNTIME UNAVAILABLE",
                genuine_dsh=False,
                detail=f"DSH failed to initialize: {type(exc).__name__}: {exc}",
            )
        return self.info

    def shutdown_runtime(self) -> None:
        self._harness = None
        self._sessions.clear()
        self._cancelled.clear()

    @property
    def ready(self) -> bool:
        return self._harness is not None

    # -- sessions and tools ------------------------------------------------

    def create_session(self, session_id: str | None = None) -> Session:
        sid = session_id or uuid.uuid4().hex[:12]
        session = Session(id=sid, created_at=datetime.now(timezone.utc))
        self._sessions[sid] = session
        return session

    def register_tool(self, spec: ToolSpec) -> None:
        self._tools[spec.name] = spec

    async def execute_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        spec = self._tools.get(name)
        if spec is None or spec.handler is None:
            raise KeyError(f"tool not registered or has no handler: {name}")
        return await spec.handler(**arguments)

    def cancel_task(self, session_id: str) -> None:
        self._cancelled.add(session_id)

    def resume_task(self, session_id: str) -> None:
        self._cancelled.discard(session_id)

    def is_cancelled(self, session_id: str) -> bool:
        return session_id in self._cancelled

    # -- delegation --------------------------------------------------------

    async def delegate_task(
        self,
        session: Session,
        *,
        system: str,
        prompt: str,
        tool_names: list[str] | None = None,
        force_tool: str | None = None,
        temperature: float = 0.1,
        timeout: float = 180.0,
    ) -> dict[str, Any]:
        """One DSH turn. Returns {content, tool_calls, usage, finish_reason}.

        Raises RuntimeError if the runtime never initialized - callers must surface
        that as a real failure, never substitute invented output.
        """
        if self._harness is None:
            raise RuntimeError("AgentRuntime not initialized - call initialize_runtime()")
        if self.is_cancelled(session.id):
            raise asyncio.CancelledError(f"session {session.id} cancelled")

        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": prompt},
        ]
        kwargs: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": temperature,
        }
        if tool_names:
            specs = [self._tools[n] for n in tool_names if n in self._tools]
            if specs:
                kwargs["tools"] = [s.as_openai() for s in specs]
                kwargs["tool_choice"] = (
                    {"type": "function", "function": {"name": force_tool}}
                    if force_tool
                    else "auto"
                )

        # DSH's client is synchronous; keep the event loop free.
        result = await asyncio.wait_for(
            asyncio.to_thread(lambda: self._harness.chat(**kwargs)),  # type: ignore[union-attr]
            timeout=timeout,
        )

        usage = result.get("usage") or {}
        session.calls += 1
        session.tokens_in += usage.get("prompt_tokens", 0) or 0
        session.tokens_out += usage.get("completion_tokens", 0) or 0

        message = result.get("message") or {}
        raw_calls = message.get("tool_calls") or []
        tool_calls: list[dict[str, Any]] = []
        for tc in raw_calls:
            fn = tc.get("function", {}) if isinstance(tc, dict) else {}
            args = fn.get("arguments")
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError:
                    args = {"_unparsed": args}
            tool_calls.append({"name": fn.get("name"), "arguments": args or {}})

        return {
            "content": message.get("content") or "",
            "tool_calls": tool_calls,
            "usage": usage,
            "finish_reason": result.get("finish_reason"),
            "salvaged": bool(result.get("salvage")),
        }

    async def structured(
        self,
        session: Session,
        *,
        system: str,
        prompt: str,
        tool: ToolSpec,
        timeout: float = 180.0,
    ) -> dict[str, Any] | None:
        """Force one tool call and return its arguments - our structured-output path."""
        self.register_tool(tool)
        result = await self.delegate_task(
            session,
            system=system,
            prompt=prompt,
            tool_names=[tool.name],
            force_tool=tool.name,
            timeout=timeout,
        )
        for call in result["tool_calls"]:
            if call["name"] == tool.name:
                return call["arguments"]
        return None

    def telemetry(self) -> dict[str, Any]:
        total_in = sum(s.tokens_in for s in self._sessions.values())
        total_out = sum(s.tokens_out for s in self._sessions.values())
        return {
            "runtime": self.info.__dict__ if self.info else None,
            "sessions": len(self._sessions),
            "llm_calls": sum(s.calls for s in self._sessions.values()),
            "tokens_in": total_in,
            "tokens_out": total_out,
            "registered_tools": sorted(self._tools),
        }


runtime = AgentRuntime()
