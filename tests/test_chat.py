"""Chat routes with stubbed model and provider, including the browser handoff."""
import sys
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from harness import chat  # noqa: E402


class ChatTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        app = FastAPI()
        app.include_router(chat.router)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://testserver")
        self.addAsyncCleanup(self.client.aclose)

    async def test_chat_runs_on_gemini(self):
        import json
        seen = {}

        def gemini(request):
            seen["url"] = str(request.url)
            seen["auth"] = request.headers["authorization"]
            seen["body"] = json.loads(request.content)
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"kind":"reply","text":"hi"}'}}]})

        real = httpx.AsyncClient
        with patch.object(chat.credentials, "get", lambda name: "test-key"), \
                patch.object(chat.httpx, "AsyncClient",
                             lambda **kw: real(transport=httpx.MockTransport(gemini), **kw)):
            raw = await chat.ask_model([{"role": "user", "content": "hello"}])
        self.assertEqual(raw, '{"kind":"reply","text":"hi"}')
        self.assertEqual(seen["url"], "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions")
        self.assertEqual(seen["auth"], "Bearer test-key")
        self.assertEqual(seen["body"]["model"], chat.CHAT_MODEL)

        with patch.object(chat.credentials, "get", lambda name: ""), self.assertRaises(chat.ChatError) as err:
            await chat.ask_model([{"role": "user", "content": "hello"}])
        self.assertIn("Gemini API key in Settings", str(err.exception))

    async def test_draft_never_opens_browser_or_sends(self):
        with (
            patch.object(chat, "ask_model", AsyncMock(return_value=(
                '{"kind":"draft","subject":"Running late","text":"Hi Priya, I will be late."}'
            ))),
            patch.object(chat.subprocess, "Popen") as launch,
        ):
            result = await self.client.post("/api/chat", json={"mode": "draft", "message": "Email Priya"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["subject"], "Running late")
        launch.assert_not_called()

    async def test_unclear_research_asks_before_calling_provider(self):
        with (
            patch.object(chat, "ask_model", AsyncMock(return_value='{"kind":"clarify","text":"Which city?"}')),
            patch.object(chat, "OlostepClient") as provider,
        ):
            provider.return_value.use_cache = False
            provider.return_value.search_public_web = AsyncMock()
            result = await self.client.post("/api/chat", json={"mode": "research", "message": "Find places nearby"})
        self.assertEqual(result.json()["kind"], "clarify")
        provider.return_value.search_public_web.assert_not_awaited()

    async def test_research_uses_only_planned_query_and_returns_real_source(self):
        with (
            patch.object(chat, "ask_model", AsyncMock(side_effect=[
                '{"kind":"search","text":"Microsoft Edge release notes"}',
                '{"kind":"reply","text":"See the release notes [1]."}',
            ])) as model,
            patch.object(chat, "OlostepClient") as provider,
        ):
            provider.return_value.use_cache = False
            provider.return_value.search_public_web = AsyncMock(return_value=[
                {"url": "https://example.com/edge", "title": "Notes", "markdown_content": "Example evidence"},
                {"url": "javascript:alert(1)", "title": "Invalid", "description": "Unusable"},
            ])
            result = await self.client.post("/api/chat", json={"mode": "research", "message": "Research Edge"})
        self.assertEqual(result.status_code, 200)
        provider.return_value.search_public_web.assert_awaited_once_with("Microsoft Edge release notes")
        self.assertIn("Example evidence", model.await_args.args[0][-1]["content"])
        self.assertEqual(result.json()["sources"], [
            {"url": "https://example.com/edge", "title": "Notes", "excerpt": "", "page_read": True},
        ])

    async def test_browser_only_opens_mail_home_after_user_action(self):
        with (
            patch.object(chat, "edge_executable", return_value=Path("msedge.exe")),
            patch.object(chat.subprocess, "Popen") as launch,
        ):
            blocked = await self.client.post("/api/chat/browser", json={"target": "source", "url": "file:///C:/test"})
            self.assertEqual(blocked.status_code, 422)
            launch.assert_not_called()
            opened = await self.client.post("/api/chat/browser", json={
                "target": "gmail", "url": "https://example.com/untrusted",
            })
        self.assertEqual(opened.status_code, 200)
        args = launch.call_args.args[0]
        self.assertTrue(any("chat-browser-profile" in arg for arg in args))
        self.assertEqual(args[-1], "https://mail.google.com/")
