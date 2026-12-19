"""Private local session contract. No server, browser or API key required."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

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

    async def test_no_input_echo(self):
        with patch.object(main, "DESKTOP", False):
            response = await self.client.post("/api/key", json={"key": {"nested": "sensitive-string"}})
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("sensitive-string", response.text)

    async def test_private_events(self):
        client = TestClient(main.app, base_url=ADDRESS)
        with self.assertRaises(WebSocketDisconnect):
            with client.websocket_connect("ws://127.0.0.1:48732/ws/test", headers={"origin": ADDRESS}):
                pass
        with patch.object(main, "session", main.LocalSession()):
            login = await self.client.post("/api/session", headers={"X-Taskey-Launch": main.session.ticket})
            with client.websocket_connect("ws://127.0.0.1:48732/ws/test", headers={
                    "origin": ADDRESS, "cookie": login.headers["set-cookie"].split(";", 1)[0]}):
                pass
