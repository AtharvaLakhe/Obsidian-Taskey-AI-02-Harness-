"""Browser goals: routing, the agent loop and its safety rules.

A fake browser and a scripted Gemini replace browser-harness and the network, so
nothing touches Chrome, the clipboard or Google.
"""
import asyncio
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from harness import browser_agent as ba  # noqa: E402
from harness import desktop  # noqa: E402

GOOGLE = {"url": "https://www.google.com/search?q=x", "title": "x - Google Search",
          "elements": ['[1] link "Images"', '[2] link "Videos"', '[3] img "Donald Trump portrait"',
                       '[4] button "Send feedback"', '[5] input:password "Password"']}
RECTS = {1: {"name": "Images", "tag": "a"}, 2: {"name": "Videos", "tag": "a"},
         3: {"name": "Donald Trump portrait", "tag": "img"}, 4: {"name": "Send feedback", "tag": "button"},
         5: {"name": "Password", "tag": "input", "type": "password"}}


class FakeBrowser:
    def __init__(self, page=GOOGLE):
        self.page, self.calls = page, []

    def snapshot(self):
        return self.page

    def open(self, url, first, show):
        self.calls.append(("open", url, first))

    def rect(self, tk):
        base = RECTS.get(tk)
        return None if base is None else {"x": 10, "y": 20, "w": 100, "h": 50, "type": "", "auto": "",
                                          "search": False, **base}

    def click(self, r):
        self.calls.append(("click", r["name"]))

    def type(self, r, text, submit):
        self.calls.append(("type", r["name"], text, submit))

    def press(self, key):
        self.calls.append(("press", key))

    def scroll(self, screens):
        self.calls.append(("scroll", screens))

    def capture(self, r):
        self.calls.append(("capture", r["name"]))
        return b"\x89PNG fake"


def script(*calls):
    """Gemini replies, one function call per turn."""
    replies = iter([{"role": "model", "parts": [{"functionCall": {"name": n, "args": a}}]} for n, a in calls])
    return lambda contents: next(replies)


def make_run(mode="live", full=False):
    return desktop.GoalRun(goal_id="g_test", goal="copy an image from Google Images", mode=mode,
                           full_permission=full, engine="browser")


class AgentLoopTests(unittest.TestCase):
    def setUp(self):
        self.clip = self.enterContext(patch.object(ba, "set_clipboard_image"))

    def run_with(self, run, browser, *calls, answer=True):
        asked = []

        def ask(step, action, reason):
            asked.append(action)
            return answer

        with patch.object(ba, "gemini", script(*calls)):
            ba.run_goal(run, ask, lambda step: None, browser)
        return asked

    def test_google_images_tab_and_copy(self):
        # The user's failing example: switch to the Images tab, copy one image.
        run, b = make_run(), FakeBrowser()
        self.run_with(run, b, ("open", {"url": "https://www.google.com/search?q=donald+trump"}),
                      ("click", {"id": 1}), ("copy_image", {"id": 3}), ("done", {"summary": "Image copied"}))
        self.assertEqual(run.result_status, "done")
        self.assertEqual([c[0] for c in b.calls], ["open", "click", "capture"])
        self.assertEqual(b.calls[1], ("click", "Images"))
        self.clip.assert_called_once_with(b"\x89PNG fake")
        self.assertTrue(all(s.posted for s in run.steps))
        self.assertEqual(run.steps[1].command, 'click "Images"')

    def test_risky_click_asks_and_denial_does_nothing(self):
        run, b = make_run(), FakeBrowser()
        asked = self.run_with(run, b, ("open", {"url": "google.com"}), ("click", {"id": 4}),
                              ("done", {"summary": "x"}), answer=False)
        self.assertEqual(asked, ['click "Send feedback"'])
        self.assertNotIn(("click", "Send feedback"), b.calls)
        self.assertEqual(run.steps[1].outcome, "denied")
        self.assertEqual(b.calls[0][1], "https://google.com")

    def test_full_permission_skips_questions(self):
        run, b = make_run(full=True), FakeBrowser()
        asked = self.run_with(run, b, ("open", {"url": "https://x.com"}), ("click", {"id": 4}),
                              ("done", {"summary": "x"}))
        self.assertEqual(asked, [])
        self.assertIn(("click", "Send feedback"), b.calls)

    def test_password_fields_are_never_typed(self):
        run, b = make_run(full=True), FakeBrowser()
        self.run_with(run, b, ("open", {"url": "https://x.com"}), ("type", {"id": 5, "text": "hunter2"}),
                      ("give_up", {"reason": "login needed"}))
        self.assertFalse([c for c in b.calls if c[0] == "type"])
        self.assertEqual(run.steps[1].outcome, "refused")
        self.assertEqual(run.result_status, "needs_input")

    def test_dry_run_does_not_open_or_modify_pages(self):
        run, b = make_run(mode="dry-run"), FakeBrowser()
        self.run_with(run, b, ("open", {"url": "https://x.com"}), ("click", {"id": 1}),
                      ("copy_image", {"id": 3}), ("done", {"summary": "x"}))
        self.assertEqual(b.calls, [])
        self.clip.assert_not_called()
        self.assertFalse(run.steps[1].posted or run.steps[2].posted)

    def test_authorization_bound_to_target(self):
        run, b = make_run(), FakeBrowser()
        def changed(*args):
            b.rect = lambda tk: None
            return True
        step = run.new_step("1", "click")
        ba.act(b, run, step, "click", {"id": 4}, True, True, changed)
        self.assertFalse(b.calls)

    def test_changed_enter_focus_and_typing_into_buttons_are_refused(self):
        run, browser = make_run(), FakeBrowser()
        def focus(tk):
            return {"name": "Go", "identity": "original", "tag": "button", "type": "submit"}
        browser.rect = focus
        def changed(*_):
            browser.rect = lambda tk: dict(focus(tk), identity="replacement")
            return True
        for action, args in [("press", {"key": "Enter"}), ("type", {"id": 4, "text": "ok"})]:
            step = run.new_step("1", action)
            ba.act(browser, run, step, action, args, True, True, changed)
            self.assertFalse(step.posted)
        self.assertFalse(browser.calls)

    def test_invalid_actions_and_sensitive_keys(self):
        run, b = make_run(), FakeBrowser()
        for action, args in [("open", {"url": "file:///example"}), ("open", {"url": "http://localhost"}),
                             ("press", {"key": "Enter"}), ("press", {"key": "Unknown"}),
                             ("click", {"id": True}), ("type", {"id": 2, "submit": "false"})]:
            with self.subTest(action=action, args=args):
                step = run.new_step("1", action)
                ba.act(b, run, step, action, args, True, True, lambda *a: False)
                self.assertFalse(step.posted)
        self.assertFalse(b.calls)

    def test_missing_or_stale_ids_are_refused(self):
        run, b = make_run(), FakeBrowser()
        self.run_with(run, b, ("open", {"url": "https://x.com"}), ("click", {}), ("click", {"id": 99}),
                      ("copy_image", {"id": 1}), ("done", {"summary": "x"}))
        self.assertEqual([s.outcome for s in run.steps[1:]], ["refused", "refused", "refused"])
        self.assertEqual([c[0] for c in b.calls], ["open"])

    def test_captcha_hands_over(self):
        page = {"url": "u", "title": "Unusual traffic from your computer", "elements": []}
        run, b = make_run(), FakeBrowser(page)
        self.run_with(run, b, ("open", {"url": "https://www.google.com"}), ("done", {"summary": "x"}))
        self.assertEqual(run.result_status, "needs_input")
        self.assertIn("captcha", run.error)

    def test_stop_ends_the_loop(self):
        run, b = make_run(), FakeBrowser()

        def stop_after_open(step):
            run.state = "stopped"

        with patch.object(ba, "gemini", script(("open", {"url": "https://x.com"}), ("click", {"id": 1}))):
            ba.run_goal(run, lambda *a: True, stop_after_open, b)
        self.assertEqual([c[0] for c in b.calls], ["open"])


class RoutingTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(desktop, "gemini_key", lambda: "test-key"))

    async def test_goals_need_a_gemini_key(self):
        # Gemini is the only planner: without a key, nothing starts and the user is told why.
        from fastapi import HTTPException
        self.enterContext(patch.object(desktop, "_active", None))
        with patch.object(desktop, "gemini_key", lambda: ""), self.assertRaises(HTTPException) as err:
            desktop.start("open notepad", "dry-run")
        self.assertEqual(err.exception.status_code, 409)
        self.assertIn("Gemini API key in Settings", err.exception.detail)
        self.assertEqual(desktop.planner(), "gemini:gemini-3.5-flash-lite")

    async def test_settings_key_is_checked_with_google_then_saved(self):
        import httpx
        from fastapi import HTTPException
        from services import credentials
        self.enterContext(patch.dict(credentials._session, {}, clear=True))
        # Other modules load the repo .env into the environment; start without it.
        self.enterContext(patch.dict("os.environ"))
        __import__("os").environ.pop("GEMINI_API_KEY", None)

        def google(status):
            transport = httpx.MockTransport(lambda req: httpx.Response(status, json={}))
            real = httpx.AsyncClient
            return patch.object(credentials.httpx, "AsyncClient",
                                lambda **kw: real(transport=transport, **kw))

        with google(400), self.assertRaises(HTTPException) as err:
            await credentials.set_gemini("bad-key")
        self.assertEqual(err.exception.status_code, 400)
        self.assertEqual(credentials.get("GEMINI_API_KEY"), "")
        with google(200):
            await credentials.set_gemini("good-key")
        self.assertEqual(credentials.get("GEMINI_API_KEY"), "good-key")
        self.assertTrue(ba.credentials.get("GEMINI_API_KEY"))

    def test_routing(self):
        for goal in ["open chrome search for image of donald trump on chrome copy one of its image from image tab",
                     "find the cheapest flight on ixigo.com from Delhi to Mumbai", "go to https://example.org"]:
            self.assertTrue(ba.is_browser_goal(goal), goal)
        for goal in ["open notepad and make a gym planner for a week", "open calculator and add 2 and 2"]:
            self.assertFalse(ba.is_browser_goal(goal), goal)

    async def test_mixed_desktop_and_web_goals_stay_with_freefall(self):
        # Regression: "chrome" anywhere in a multi-step goal sent Notepad steps to the browser agent.
        self.enterContext(patch.object(desktop, "_active", None))
        self.enterContext(patch.object(ba, "available", lambda: True))
        self.enterContext(patch.object(desktop, "ensure_config", lambda: None))
        fake = [sys.executable, str(ROOT / "tests" / "fake_freefall.py")]
        self.enterContext(patch.object(desktop, "freefall_command", lambda: fake))
        run = desktop.start("open notepad, then open chrome", "dry-run")
        self.assertEqual(run.engine, "desktop")
        await asyncio.to_thread(desktop.stop, run)

    async def test_browser_goal_runs_through_the_shared_confirmation_relay(self):
        import tempfile
        from harness import agentic
        self.enterContext(patch.object(agentic, "MEMORY_FILE",
                                      Path(self.enterContext(tempfile.TemporaryDirectory())) / "memory.jsonl"))
        self.enterContext(patch.object(desktop, "_active", None))
        self.enterContext(patch.object(ba, "available", lambda: True))
        b = FakeBrowser()
        replies = script(("open", {"url": "https://x.com"}), ("click", {"id": 4}), ("done", {"summary": "ok"}))
        self.enterContext(patch.object(ba, "gemini", replies))
        self.enterContext(patch.object(ba, "Browser", lambda: b))
        run = desktop.start("search google for x", "live")
        self.assertEqual(run.engine, "browser")
        for _ in range(200):
            if run.state == "needs_confirmation":
                break
            await asyncio.sleep(0.02)
        self.assertEqual(run.confirmation["action"], 'click "Send feedback"')
        desktop.answer(run, True, run.confirmation["id"])
        for _ in range(200):
            if run.state in ("done", "failed"):
                break
            await asyncio.sleep(0.02)
        self.assertEqual(run.state, "done")
        self.assertIn(("click", "Send feedback"), b.calls)


if __name__ == "__main__":
    unittest.main(verbosity=2)
