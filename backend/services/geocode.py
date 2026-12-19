"""Geocoding via OpenStreetMap Nominatim. Free, no key, requires a real User-Agent.

Results are cached on disk because Nominatim asks for at most 1 request/second and a
hackathon demo re-runs the same London itinerary constantly.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import httpx

CACHE_FILE = Path(__file__).resolve().parents[2] / ".cache" / "geocode.json"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "TaskeyAI/0.1 (hackathon demo; contact: local)"

_lock = asyncio.Lock()


def _load() -> dict[str, list[float] | None]:
    if CACHE_FILE.exists():
        try:
            return json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}
    return {}


def _save(cache: dict[str, list[float] | None]) -> None:
    CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
    CACHE_FILE.write_text(json.dumps(cache, indent=1), encoding="utf-8")


async def geocode(query: str, city_hint: str | None = None) -> tuple[float, float] | None:
    """Return (lat, lon) or None. None means 'unknown', never a guessed coordinate."""
    key = f"{query}|{city_hint or ''}".lower()
    cache = _load()
    if key in cache:
        value = cache[key]
        return (value[0], value[1]) if value else None

    search = f"{query}, {city_hint}" if city_hint else query
    async with _lock:
        try:
            async with httpx.AsyncClient(timeout=20.0) as client:
                resp = await client.get(
                    NOMINATIM,
                    params={"q": search, "format": "json", "limit": 1},
                    headers={"User-Agent": USER_AGENT},
                )
            resp.raise_for_status()
            rows = resp.json()
        except Exception:
            return None
        await asyncio.sleep(1.1)  # Nominatim courtesy rate limit

    if not rows:
        cache[key] = None
        _save(cache)
        return None

    lat, lon = float(rows[0]["lat"]), float(rows[0]["lon"])
    cache[key] = [lat, lon]
    _save(cache)
    return (lat, lon)


async def geocode_many(
    queries: list[str], city_hint: str | None = None
) -> dict[str, tuple[float, float]]:
    """Sequential by design - Nominatim's usage policy asks for 1 req/sec."""
    out: dict[str, tuple[float, float]] = {}
    for q in queries:
        if (coords := await geocode(q, city_hint)) is not None:
            out[q] = coords
    return out
