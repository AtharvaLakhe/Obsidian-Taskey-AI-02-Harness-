"""Geocoding via OpenStreetMap Nominatim. Free, no key, requires a real User-Agent.

Results are cached on disk to avoid repeating lookups.
"""
from __future__ import annotations

import asyncio
import json
import math
from paths import CACHE

import httpx

CACHE_FILE = CACHE / "geocode.json"
NOMINATIM = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "Taskey/1.1 (https://taskey-travel.vercel.app)"

_lock = asyncio.Lock()


def _load() -> dict[str, list[float] | None]:
    if CACHE_FILE.exists():
        try:
            data = json.loads(CACHE_FILE.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            return {}
        return data if isinstance(data, dict) else {}
    return {}


def _save(cache: dict[str, list[float] | None]) -> None:
    # A cache write failure must never fail the search.
    try:
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    except OSError:
        pass


async def geocode(query: str, city_hint: str | None = None) -> tuple[float, float] | None:
    """Return (lat, lon) or None. None means 'unknown', never a guessed coordinate."""
    key = f"{query}|{city_hint or ''}".lower()
    search = f"{query}, {city_hint}" if city_hint else query
    # The whole read-fetch-write cycle holds the lock, so two concurrent lookups
    # cannot load the same cache and overwrite each other's saved entry.
    async with _lock:
        cache = _load()
        if key in cache:
            value = cache[key]
            try:
                return (float(value[0]), float(value[1])) if value else None
            except (TypeError, ValueError, IndexError, KeyError):
                pass  # corrupt entry: fetch a fresh value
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

        if not isinstance(rows, list) or not rows or not isinstance(rows[0], dict):
            cache[key] = None
            _save(cache)
            return None

        try:
            lat, lon = float(rows[0]["lat"]), float(rows[0]["lon"])
        except (KeyError, TypeError, ValueError):
            lat = lon = math.nan
        if not (math.isfinite(lat) and math.isfinite(lon)):
            cache[key] = None
            _save(cache)
            return None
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
