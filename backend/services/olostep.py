"""Olostep web-data client.

Olostep is the real data layer: it fetches booking pages with JS rendering and
residential IPs, which is how we get genuine Booking.com / Agoda listings without
defeating anti-bot protections ourselves.

Every call emits OlostepCall telemetry so the Agent Tray can show exactly what was
fetched and what it cost. There is no silent fallback: if the key is missing or a
call fails, that surfaces as a visible failure, never as invented data.
"""
from __future__ import annotations

import hashlib
import json
from services import credentials
import time
import uuid
from datetime import datetime, timezone
from paths import CACHE
from pathlib import Path
from typing import Any, Awaitable, Callable

import httpx

from schemas.models import OlostepCall

API_BASE = "https://api.olostep.com/v1"
CACHE_DIR = CACHE / "olostep"

# Documented credit costs - used for the live balance meter in the tray.
COST_SCRAPE = 1
COST_PARSER = 2
COST_LLM_EXTRACT = 10
CREDIT_ALLOWANCE = 5000

# Credits this app has spent, persisted so the footer meter survives restarts. It is
# our own count of successful calls, not Olostep's account balance - probes run
# outside the app are not in it.
USAGE_FILE = CACHE_DIR.parent / "olostep_usage.json"

# Key under which every cached result records when Olostep actually fetched it, so
# recorded mode can show the original retrieval time (spec section 22).
FETCHED_AT_KEY = "_taskey_fetched_at"


def _load_usage() -> int:
    try:
        return int(json.loads(USAGE_FILE.read_text(encoding="utf-8")).get("credits_used", 0))
    except (OSError, ValueError):
        return 0


def _add_usage(credits: int) -> None:
    USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
    USAGE_FILE.write_text(json.dumps({"credits_used": _load_usage() + credits}), encoding="utf-8")


def app_credits_used() -> int:
    return _load_usage()


class OlostepError(RuntimeError):
    pass


class MissingKeyError(OlostepError):
    pass


class OlostepClient:
    def __init__(
        self,
        api_key: str | None = None,
        on_call: Callable[[OlostepCall], Awaitable[None]] | None = None,
        use_cache: bool = False,
    ) -> None:
        """`use_cache=True` serves stored results instead of calling Olostep. Only
        recorded mode may do that. Live mode always fetches, and every successful
        fetch is still written to disk so it can be replayed as recorded data later."""
        self.api_key = (api_key if api_key is not None else credentials.get("OLOSTEP_API_KEY")).strip()
        self.on_call = on_call
        self.use_cache = use_cache
        self.calls: list[OlostepCall] = []
        self.credits_used = 0
        CACHE_DIR.mkdir(parents=True, exist_ok=True)

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    @property
    def credits_remaining(self) -> int:
        return max(CREDIT_ALLOWANCE - app_credits_used(), 0)

    async def search_public_web(self, query: str) -> list[dict[str, Any]]:
        """Search and retrieve a small set of public pages in one request."""
        if not self.configured:
            raise MissingKeyError("Connect Olostep in Settings to research the web.")
        if self.use_cache:
            raise OlostepError("Switch to live data in Settings to research the web.")
        try:
            async with httpx.AsyncClient(timeout=40) as client:
                response = await client.post(
                    f"{API_BASE}/searches",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "query": query,
                        "limit": 4,
                        "scrape_options": {"formats": ["markdown"], "timeout": 25},
                    },
                )
                response.raise_for_status()
                body = response.json()
                links = body["result"]["links"]
                credits = body.get("credits_consumed")
                if not isinstance(links, list):
                    raise ValueError("Invalid search results")
        except httpx.HTTPStatusError as exc:
            raise OlostepError(f"Web research failed (Olostep HTTP {exc.response.status_code}).") from exc
        except (httpx.RequestError, KeyError, TypeError, ValueError) as exc:
            raise OlostepError("Olostep did not return usable search results. Try again.") from exc
        if type(credits) is int and credits > 0:
            _add_usage(credits)
        return links

    def _cache_path(self, payload: dict[str, Any]) -> Path:
        key = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode()
        ).hexdigest()[:24]
        return CACHE_DIR / f"{key}.json"

    async def _emit(self, call: OlostepCall) -> None:
        self.calls.append(call)
        if call.ok and not call.cached:
            self.credits_used += call.credits
            _add_usage(call.credits)
        if self.on_call:
            await self.on_call(call)

    async def scrape(
        self,
        url: str,
        *,
        formats: list[str] | None = None,
        llm_extract_schema: dict[str, Any] | None = None,
        parser_id: str | None = None,
        country: str | None = None,
        wait_before_scraping: int | None = None,
        keep_scripts: bool = False,
        timeout: float = 120.0,
        row_counter: Callable[[dict[str, Any]], int] | None = None,
    ) -> dict[str, Any]:
        """One Olostep scrape. Returns the raw `result` object from the API, plus
        FETCHED_AT_KEY holding when Olostep actually fetched it.

        `row_counter` lets the caller report how many records it parsed out of the
        page - a markdown fetch has no JSON rows, so without it the tray shows 0."""
        count = row_counter or _count_rows
        payload: dict[str, Any] = {"url_to_scrape": url, "formats": formats or ["markdown"]}
        if llm_extract_schema is not None:
            payload["llm_extract"] = {"schema": llm_extract_schema}
            payload["formats"] = list({*payload["formats"], "json"})
            mode, credits = "llm_extract", COST_LLM_EXTRACT
        elif parser_id is not None:
            payload["parser"] = {"id": parser_id}
            mode, credits = "parser", COST_PARSER
        else:
            mode, credits = ("markdown" if "markdown" in payload["formats"] else "html"), COST_SCRAPE
        if keep_scripts:
            payload["remove_css_selectors"] = "none"
        if country:
            payload["country"] = country
        if wait_before_scraping:
            payload["wait_before_scraping"] = wait_before_scraping

        call = OlostepCall(
            call_id=uuid.uuid4().hex[:8],
            endpoint="/v1/scrapes",
            target_url=url,
            mode=mode,
            parser_id=parser_id,
            credits=credits,
            started_at=datetime.now(timezone.utc),
        )

        cache_file = self._cache_path(payload)
        if self.use_cache and not cache_file.exists() and payload["formats"] == ["markdown", "html"]:
            # Earlier desktop versions saved only the markdown for hotel searches.
            cache_file = self._cache_path({**payload, "formats": ["markdown"]})
        if self.use_cache and cache_file.exists():
            call.cached = True
            call.ok = True
            call.http_status = 200
            call.credits = 0
            data = json.loads(cache_file.read_text(encoding="utf-8"))
            if FETCHED_AT_KEY not in data:
                # Older cache files predate the timestamp; the file's mtime is when it
                # was written, which is when Olostep returned it.
                data[FETCHED_AT_KEY] = datetime.fromtimestamp(
                    cache_file.stat().st_mtime, tz=timezone.utc
                ).isoformat()
            call.rows_extracted = count(data)
            await self._emit(call)
            return data

        if self.use_cache:
            # Recorded mode with nothing recorded for this search. Fetching live here
            # would put fresh data behind a RECORDED label - refuse instead.
            call.ok = False
            call.error = "no recorded data for this search"
            await self._emit(call)
            raise OlostepError(
                "Recorded mode has no saved Olostep result for this search. "
                "Run it once in live mode first."
            )

        if not self.configured:
            call.ok = False
            call.error = "OLOSTEP_API_KEY not set"
            await self._emit(call)
            raise MissingKeyError(
                "OLOSTEP_API_KEY is not set. Get a free key (500 credits, no card) "
                "at https://www.olostep.com/auth/ and put it in .env"
            )

        started = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                resp = await client.post(
                    f"{API_BASE}/scrapes",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                )
            call.http_status = resp.status_code
            call.latency_ms = int((time.perf_counter() - started) * 1000)
            resp.raise_for_status()
            body = resp.json()
            result = body.get("result", body)
            result[FETCHED_AT_KEY] = datetime.now(timezone.utc).isoformat()
            call.ok = True
            call.rows_extracted = count(result)
            # Always record, so this real fetch can be replayed in recorded mode.
            cache_file.write_text(json.dumps(result, default=str), encoding="utf-8")
            await self._emit(call)
            return result
        except httpx.HTTPStatusError as exc:
            call.ok = False
            call.error = f"Olostep returned HTTP {exc.response.status_code}"
            await self._emit(call)
            raise OlostepError(call.error) from exc
        except Exception as exc:  # network, timeout, bad json
            call.latency_ms = int((time.perf_counter() - started) * 1000)
            call.ok = False
            call.error = f"{type(exc).__name__}: {exc}"
            await self._emit(call)
            raise OlostepError(call.error) from exc

    def telemetry(self) -> dict[str, Any]:
        """Snapshot for the tray's Data Layer panel."""
        return {
            "configured": self.configured,
            "calls": [c.model_dump(mode="json") for c in self.calls],
            "total_calls": len(self.calls),
            "ok_calls": sum(1 for c in self.calls if c.ok),
            "failed_calls": sum(1 for c in self.calls if not c.ok),
            "cache_hits": sum(1 for c in self.calls if c.cached),
            "credits_used": self.credits_used,
            "credits_remaining": self.credits_remaining,
            "rows_extracted": sum(c.rows_extracted for c in self.calls),
        }


def _count_rows(data: Any) -> int:
    if isinstance(data, dict):
        # llm_extract output lands in json_content (str or dict in Olostep responses).
        jc = data.get("json_content")
        if isinstance(jc, str) and jc.strip():
            try:
                jc = json.loads(jc)
            except json.JSONDecodeError:
                jc = None
        if isinstance(jc, (dict, list)):
            return _count_rows(jc)
        for key in ("hotels", "results", "items", "organic", "places"):
            value = data.get(key)
            if isinstance(value, list):
                return len(value)
        for value in data.values():
            if isinstance(value, list) and value and isinstance(value[0], dict):
                return len(value)
    if isinstance(data, list):
        return len(data)
    return 0
