"""Geocoding handles malformed Nominatim replies and a bad cache without crashing."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from services import geocode  # noqa: E402


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self.payload


class FakeClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = 0

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, *args, **kwargs):
        self.calls += 1
        return FakeResponse(self.payload)


class GeocodeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(geocode, "CACHE_FILE", folder / "geocode.json"))
        self.enterContext(patch.object(geocode.asyncio, "sleep", AsyncMock()))
        geocode._lock = asyncio.Lock()

    async def lookup(self, payload):
        client = FakeClient(payload)
        with patch.object(geocode.httpx, "AsyncClient", lambda **kw: client):
            result = await geocode.geocode("India Gate", "Delhi")
        return result, client.calls

    async def test_valid_reply_is_cached(self):
        result, calls = await self.lookup([{"lat": "28.6129", "lon": "77.2295"}])
        self.assertEqual(result, (28.6129, 77.2295))
        self.assertEqual(calls, 1)
        again, calls = await self.lookup([{"lat": "0", "lon": "0"}])
        self.assertEqual(again, (28.6129, 77.2295))
        self.assertEqual(calls, 0, "the cached value must be used")

    async def test_unexpected_replies_return_none_and_are_cached(self):
        for payload in ({"error": "rate limited"}, "not a list", [], [{"lat": "abc", "lon": "77"}],
                        [{}], [None], [{"lat": "NaN", "lon": "77"}]):
            with self.subTest(payload=payload):
                geocode.CACHE_FILE.unlink(missing_ok=True)
                result, calls = await self.lookup(payload)
                self.assertIsNone(result)
                self.assertEqual(calls, 1)
                again, calls = await self.lookup(payload)
                self.assertIsNone(again)
                self.assertEqual(calls, 0, "a None result must also be cached")

    async def test_corrupt_cache_file_is_ignored(self):
        geocode.CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        for raw in ("[]", "not json", '"text"', '{"india gate|delhi": "bad"}'):
            with self.subTest(raw=raw):
                geocode.CACHE_FILE.write_text(raw, encoding="utf8")
                result, calls = await self.lookup([{"lat": "28.6", "lon": "77.2"}])
                self.assertEqual(result, (28.6, 77.2))
                self.assertEqual(calls, 1)

    async def test_cache_write_failure_does_not_fail_the_lookup(self):
        # A directory at the cache path makes both reading and writing fail.
        geocode.CACHE_FILE.mkdir(parents=True)
        result, _ = await self.lookup([{"lat": "28.6", "lon": "77.2"}])
        self.assertEqual(result, (28.6, 77.2))


if __name__ == "__main__":
    unittest.main(verbosity=2)
