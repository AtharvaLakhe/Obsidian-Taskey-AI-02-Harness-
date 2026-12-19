"""Private local session contract. No server, browser or API key required."""
import sys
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
        self.assertEqual((await self.client.get("/api/goals")).status_code, 403)
        session = main.LocalSession()
        self.enterContext(patch.object(main, "session", session))
        headers = {"X-Taskey-Launch": session.ticket}
        self.assertEqual((await self.client.post("/api/session", headers=headers | {"Origin": "null"})).status_code, 403)
        login = await self.client.post("/api/session", headers=headers)
        self.assertEqual(login.status_code, 204)
        self.assertIn("HttpOnly", login.headers["set-cookie"])
        self.assertIn("samesite=strict", login.headers["set-cookie"].lower())
        self.assertEqual((await self.client.post("/api/session", headers=headers)).status_code, 403)
        for _ in range(2):
            response = await self.client.get("/api/goals")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual((await self.client.get("/api/goals", headers={"Origin": "http://localhost:5173"})).status_code, 403)
        with patch.object(main, "session", main.LocalSession()):
            self.assertEqual((await self.client.get("/api/goals")).status_code, 403)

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
        async def handshake(cookie=b""):
            receive = AsyncMock(side_effect=[{"type": "websocket.connect"}, {"type": "websocket.disconnect", "code": 1000}])
            send = AsyncMock()
            await main.app({"type": "websocket", "scheme": "ws", "path": "/ws/test", "query_string": b"",
                            "headers": [(b"host", b"127.0.0.1:48732"), (b"origin", ADDRESS.encode()),
                                        (b"cookie", cookie)]}, receive, send)
            return send.await_args_list[0].args[0]["type"]

        self.assertEqual(await handshake(), "websocket.close")
        with patch.object(main, "session", main.LocalSession()):
            login = await self.client.post("/api/session", headers={"X-Taskey-Launch": main.session.ticket})
            cookie = login.headers["set-cookie"].split(";", 1)[0].encode()
            self.assertEqual(await handshake(cookie), "websocket.accept")


class ChildTests(unittest.TestCase):
    def test_unrelated_keys_stay_out_of_browser(self):
        from harness.browser_agent import Browser
        with patch.dict("os.environ", OLOSTEP_API_KEY="secret", GEMINI_API_KEY="secret",
                        OCR_SPACE_API_KEY="secret", OTHER_TOKEN="secret"):
            env = Browser().env
            self.assertNotIn("secret", env.values())
            self.assertIn("PATH", env)
