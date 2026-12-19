"""Private local session contract. No server, browser or API key required."""
import os
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
import main

ADDRESS = "http://127.0.0.1:48732"


class SessionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.enterContext(patch.object(main, "DESKTOP", True))
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=main.app), base_url=ADDRESS, headers={"Origin": ADDRESS}))

    async def test_private_session(self):
        token = getattr(main, "SESSION_TOKEN", "test-token")
        body = {"goal": "open calculator", "mode": "dry-run"}
        with patch.object(main.desktop, "start", return_value=SimpleNamespace(goal_id="unit")) as start:
            self.assertEqual((await self.client.post("/api/goal", json=body)).status_code, 403)
            for path, headers in [("/api/goal", {"X-Taskey-Token": token}), ("/api/goal?t=" + token, {})]:
                response = await self.client.post(path, json=body, headers=headers)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["cache-control"], "no-store")
                self.assertEqual(response.headers["x-content-type-options"], "nosniff")
            self.assertEqual(start.call_count, 2)
            for headers in [{"Origin": "null"}, {"Sec-Fetch-Site": "cross-site"}, {"Origin": "http://localhost:5173"}]:
                response = await self.client.post("/api/goal?t=" + token, json=body, headers=headers)
                self.assertEqual(response.status_code, 403)
        with patch.object(main, "SESSION_TOKEN", "changed"):
            self.assertEqual((await self.client.get("/api/goals?t=" + token)).status_code, 403)

    async def test_health_and_docs(self):
        with patch.object(main.runtime, "info", SimpleNamespace(kind="fixture")):
            self.assertEqual((await self.client.get("/api/health")).status_code, 200)
        for path in ("/docs", "/redoc", "/openapi.json"):
            self.assertEqual((await self.client.get(path)).status_code, 404)

    async def test_safe_summary(self):
        from schemas.models import Hotel, Requirements
        from datetime import datetime, timezone
        hotel = Hotel(id="h", name="Stay", provider="Fixture", currency="<script>", base_price=1500,
                      source_url="javascript:alert(1)", retrieved_at=datetime.now(timezone.utc))
        task = SimpleNamespace(hotels=[hotel], recommendations={}, approved_hotel_id="h",
                               requirements=Requirements(), checkout={}, explanation=[], route_order=[], require=lambda *_: None)
        with patch.object(main, "_task_or_404", return_value=task):
            with patch.object(main, "DESKTOP", False):
                response = await self.client.get("/api/task/test/summary.html")
                self.assertEqual(response.status_code, 200)
                self.assertNotIn("<script>", response.text)
                self.assertIn("&lt;script&gt;", response.text)
                self.assertNotIn("<a ", response.text)
                self.assertIn("default-src 'none'", response.headers["content-security-policy"])
                hotel.source_url = "https://example.org/"
                self.assertIn('<a href="https://example.org/"', main.render_summary(task))

    async def test_large_and_streamed_inputs(self):
        async def chunks():
            for _ in range(5):
                yield b"x" * (256 * 1024)
        with patch.object(main, "DESKTOP", False):
            for data in (b"x" * (1024 * 1024 + 1), chunks()):
                response = await self.client.post("/api/key", content=data, headers={"Content-Type": "application/json"})
                self.assertEqual(response.status_code, 413)

    async def test_no_input_echo(self):
        with patch.object(main, "DESKTOP", False):
            response = await self.client.post("/api/key", json={"key": {"nested": "sensitive-string"}})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("sensitive-string", response.text)

    async def test_private_events(self):
        async def handshake(query=b""):
            receive = AsyncMock(side_effect=[{"type": "websocket.connect"}, {"type": "websocket.disconnect", "code": 1000}])
            send = AsyncMock()
            await main.app({"type": "websocket", "scheme": "ws", "path": "/ws/test", "query_string": query,
                            "headers": [(b"host", b"127.0.0.1:48732"), (b"origin", ADDRESS.encode())]}, receive, send)
            return send.await_args_list[0].args[0]["type"]

        self.assertEqual(await handshake(), "websocket.close")
        self.assertEqual(await handshake(b"t=" + main.SESSION_TOKEN.encode()), "websocket.accept")


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(main.credentials, "DATA", self.folder))
        self.enterContext(patch.object(main.credentials, "DESKTOP", True))
        self.enterContext(patch.object(main.updates, "DATA", self.folder))
        self.enterContext(patch.dict(main.credentials._configured, {}))

    def test_migrate(self):
        path = self.folder / ".env"
        path.write_bytes(b"# Keep\r\nGEMINI_API_KEY='first'\r\nOTHER=ok\r\nOLOSTEP_API_KEY=second\r\nOCR_SPACE_API_KEY=third\r\n")
        with patch.object(main.credentials, "save") as save:
            main.credentials.migrate_env()
        self.assertEqual(dict(c.args for c in save.call_args_list),
                         dict(GEMINI_API_KEY="first", OLOSTEP_API_KEY="second", OCR_SPACE_API_KEY="third"))
        self.assertEqual(path.read_bytes(), b"# Keep\r\nOTHER=ok\r\n")

    def test_failed_save_keeps_original(self):
        path = self.folder / ".env"
        before = b"GEMINI_API_KEY=fixture\nLOCAL_MODEL=model\n"
        path.write_bytes(before)
        with patch.object(main.credentials, "save", side_effect=OSError):
            main.credentials.migrate_env()
        self.assertEqual(path.read_bytes(), before)
        (self.folder / "keys").mkdir()
        (self.folder / "keys/GEMINI_API_KEY.dpapi").touch()
        with patch.object(main.credentials, "save") as save:
            main.credentials.migrate_env()
            save.assert_not_called()
        self.assertEqual(path.read_bytes(), before)

    def test_cleanup(self):
        old, fresh, busy, other = [self.folder / name for name in ("update-old", "update-new", "update-busy", "other")]
        for path in (old, fresh, busy, other):
            path.mkdir()
            (path / "TaskeySetup.exe").touch()
            if path != fresh:
                os.utime(path, (time.time() - 7200,) * 2)
        proc = SimpleNamespace(args=[str(busy / "TaskeySetup.exe")], poll=lambda: None)
        with patch.object(main.updates, "installer", proc):
            main.updates.cleanup()
        self.assertFalse(old.exists())
        self.assertTrue(fresh.exists() and busy.exists() and other.exists())


class ChildTests(unittest.TestCase):
    def test_unrelated_keys_stay_out_of_browser(self):
        from harness.browser_agent import Browser
        with patch.dict("os.environ", OLOSTEP_API_KEY="secret", GEMINI_API_KEY="secret",
                        OCR_SPACE_API_KEY="secret", OTHER_TOKEN="secret"):
            env = Browser().env
            self.assertNotIn("secret", env.values())
            self.assertIn("PATH", env)
