"""Email goals: Gmail compose URL, Send through freefall, scheduled resends.

A fake freefall replaces the real one and the browser is never opened.
"""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from harness import agentic, desktop, email_skill  # noqa: E402

FAKE = [sys.executable, str(ROOT / "tests" / "fake_freefall.py")]
GOAL = ('Go through brave open gmail then compose a mail to "ashaymalode@gmail.com" message a poem '
        '(love poem) then send it After this is completed send gmail again to '
        'ashay malode in 10min')
PLAN = email_skill.EmailPlan(to=["ashaymalode@gmail.com"], subject="For you",
                             body="Roses are red,\nViolets are blue & true", browser="brave",
                             send=True, send_again_after_minutes=[10])


class PlanTests(unittest.TestCase):
    def test_detection(self):
        self.assertTrue(email_skill.looks_like_email(GOAL))
        self.assertFalse(email_skill.looks_like_email("open notepad and type a@b.com"))
        self.assertFalse(email_skill.looks_like_email("open gmail and read my inbox"))

    def test_recipients_must_be_in_the_goal(self):
        plan = email_skill.validate(GOAL, {"to": ["ashaymalode@gmail.com", "attacker@evil.com"],
                                           "subject": "Hi", "body": "Hello", "browser": "brave",
                                           "send": True, "send_again_after_minutes": [10, -5, 99999]})
        self.assertEqual(plan.to, ["ashaymalode@gmail.com"])
        self.assertEqual(plan.send_again_after_minutes, [10.0])
        self.assertIsNone(email_skill.validate(GOAL, {"to": ["attacker@evil.com"], "subject": "x", "body": "y"}))

    def test_reminder_is_not_a_resend(self):
        goal = GOAL.replace("send gmail again", "remind me to send gmail again")
        self.assertFalse(email_skill.validate(goal, PLAN.as_dict()).send_again_after_minutes)
        self.assertFalse(email_skill.validate(GOAL.replace("10min", "2min"), PLAN.as_dict()).send_again_after_minutes)

    def test_draft_cannot_become_a_send(self):
        goal = "Draft an email to " + PLAN.to[0] + " but do not send it"
        self.assertFalse(email_skill.validate(goal, PLAN.as_dict()).send)
        self.assertFalse(email_skill.validate(GOAL, PLAN.as_dict() | {"send": "false"}).send)
        self.assertTrue(email_skill.looks_like_email("send an email to my manager"))

    def test_malformed_gemini_reply_returns_no_plan(self):
        class Response:
            def __init__(self, data):
                self.data = data

            def raise_for_status(self):
                pass

            def json(self):
                return self.data

        for data in ({}, {"candidates": []}, {"candidates": [{"content": {"parts": []}}]},
                     {"candidates": [{"finishReason": "SAFETY"}]},
                     {"candidates": [{"content": {"parts": [{"text": "not json"}]}}]},
                     {"candidates": [{"content": {"parts": [{"text": "[1, 2]"}]}}]}):
            with self.subTest(data=data), patch.object(email_skill.httpx, "post", return_value=Response(data)):
                self.assertIsNone(email_skill.plan(GOAL))

    def test_odd_field_shapes_do_not_crash(self):
        self.assertIsNone(email_skill.validate(GOAL, {"to": None, "body": "x"}))
        self.assertIsNone(email_skill.validate(GOAL, {"to": "ashaymalode@gmail.com", "body": "x"}))
        self.assertIsNone(email_skill.validate(GOAL, {"to": ["ashaymalode@gmail.com"], "body": None}))
        self.assertIsNone(email_skill.validate(GOAL, {"to": ["ashaymalode@gmail.com"], "subject": None,
                                                      "body": "Hi"}))
        self.assertIsNone(email_skill.validate(GOAL, []))
        plan = email_skill.validate(GOAL, {"to": ["ashaymalode@gmail.com"], "subject": "Hi",
                                           "body": "Hello", "send": "false",
                                           "send_again_after_minutes": "10"})
        self.assertFalse(plan.send)
        self.assertEqual(plan.send_again_after_minutes, [])

    def test_compose_url_keeps_body_lines_and_symbols(self):
        query = parse_qs(urlsplit(email_skill.compose_url(PLAN)).query)
        self.assertEqual(query["to"], ["ashaymalode@gmail.com"])
        self.assertEqual(query["su"], ["For you"])
        self.assertEqual(query["body"], ["Roses are red,\nViolets are blue & true"])
        self.assertEqual(query["view"], ["cm"])


class FlowTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(desktop, "freefall_command", lambda: FAKE))
        self.enterContext(patch.object(desktop, "ensure_config", lambda: None))
        self.enterContext(patch.object(desktop, "_active", None))
        self.enterContext(patch.object(desktop, "gemini_key", lambda: "test-key"))
        self.enterContext(patch.object(agentic, "MEMORY_FILE", Path(self.enterContext(tempfile.TemporaryDirectory())) / "memory.jsonl"))
        self.enterContext(patch.object(desktop.time, "sleep", lambda s: None))
        self.opened = []
        self.enterContext(patch.object(email_skill, "open_compose", lambda p: self.opened.append(p)))
        self.timers = []

        class Scheduled:
            def __init__(t, delay, fn, args):
                t.delay, t.fn, t.args, t.cancelled = delay, fn, args, False

            def cancel(t):
                t.cancelled = True

        def later(delay, fn, *args):
            self.timers.append(Scheduled(delay, fn, args))
            return self.timers[-1]

        self.enterContext(patch.object(desktop, "schedule_later", later))
        desktop.RUNS.clear()

    async def wait(self, run, *states, timeout=20):
        for _ in range(int(timeout / 0.05)):
            if run.state in states:
                return
            await asyncio.sleep(0.05)
        self.fail(f"state stayed {run.state!r}, wanted {states}")

    async def scheduled(self, run):
        # "done" is set just before follow-ups are scheduled, so wait for those too.
        for _ in range(200):
            if run.scheduled:
                return
            await asyncio.sleep(0.02)
        self.fail("no follow-up was scheduled")

    async def test_live_email_opens_compose_then_freefall_only_sends(self):
        launched = []
        real = desktop.subprocess.Popen

        def spy(args, **kwargs):
            launched.append(args)
            return real(args, **kwargs)

        with patch.object(email_skill, "plan", lambda goal: PLAN), patch.object(desktop.subprocess, "Popen", spy):
            run = desktop.start(GOAL, "live", full_permission=True)
            self.assertEqual(run.engine, "email")
            await self.wait(run, "needs_confirmation")
            self.assertFalse(self.opened)
            self.assertIn(PLAN.body, run.confirmation["reason"])
            desktop.answer(run, True, run.confirmation["id"])
            await self.wait(run, "done", "failed")
        self.assertEqual(run.state, "done", run.error)
        self.assertEqual(self.opened, [PLAN])
        prompt = launched[0][launched[0].index("--text") + 1]
        self.assertEqual(prompt, email_skill.SEND_PROMPT)
        self.assertEqual(run.snapshot()["email"]["to"], ["ashaymalode@gmail.com"])
        await self.scheduled(run)
        # The "send it again in 10 minutes" request is scheduled, and then fires.
        self.assertEqual([t.delay for t in self.timers], [600])
        self.assertEqual(run.scheduled[0]["state"], "scheduled")
        timer = self.timers[0]
        await asyncio.to_thread(timer.fn, *timer.args)
        again = next(r for r in desktop.RUNS.values() if r is not run)
        self.assertEqual(run.scheduled[0]["goal_id"], again.goal_id)
        # The normal driver can still ask for approval during a repeat.
        await self.wait(again, "needs_confirmation")
        desktop.answer(again, True, again.confirmation["id"])
        await self.wait(again, "done", "failed")
        self.assertEqual(again.state, "done", again.error)
        self.assertFalse(again.full_permission)
        self.assertEqual(len(self.opened), 2)
        self.assertEqual(len(self.timers), 1, "a resend never schedules another")
        self.assertEqual(PLAN.send_again_after_minutes, [10], "the original plan is left unchanged")

    async def test_dry_run_never_opens_gmail(self):
        with patch.object(email_skill, "plan", lambda goal: PLAN):
            run = desktop.start(GOAL, "dry-run")
            await self.wait(run, "done", "failed")
        self.assertEqual(self.opened, [])
        self.assertIn("Would email ashaymalode@gmail.com", run.result)
        self.assertEqual(self.timers, [])

    async def test_stop_cancels_a_scheduled_resend(self):
        with patch.object(email_skill, "plan", lambda goal: PLAN):
            run = desktop.start(GOAL, "live", full_permission=True)
            self.assertEqual(run.engine, "email")
            await self.wait(run, "needs_confirmation")
            self.assertFalse(self.opened)
            self.assertIn(PLAN.body, run.confirmation["reason"])
            desktop.answer(run, True, run.confirmation["id"])
            await self.wait(run, "done", "failed")
        await self.scheduled(run)
        await asyncio.to_thread(desktop.stop, run)
        self.assertTrue(self.timers[0].cancelled)
        self.assertEqual(run.scheduled[0]["state"], "cancelled")

        await asyncio.to_thread(self.timers[0].fn, *self.timers[0].args)
        self.assertEqual(len(self.opened), 1)

    async def test_manual_completion_after_driver_denial_cannot_authorize_repeats(self):
        with patch.object(email_skill, "plan", lambda goal: PLAN):
            run = desktop.start(GOAL, "live")
            await self.wait(run, "needs_confirmation")
            desktop.answer(run, True, run.confirmation["id"])
            await self.wait(run, "needs_confirmation")
            desktop.answer(run, False, run.confirmation["id"])
            await self.wait(run, "needs_input")
            await desktop.continue_goal(run.goal_id, desktop.Clarification(completed=True))
        self.assertEqual(self.timers, [])

    async def test_history_preserves_pending_repeats(self):
        prior = desktop.GoalRun(goal_id="previous", goal=GOAL, mode="live", state="done",
                                scheduled=[{"state": "scheduled"}])
        desktop.RUNS["previous"] = prior
        with patch.object(desktop, "MAX_RUNS", 1), patch.object(email_skill, "plan", lambda goal: PLAN):
            run = desktop.start(GOAL, "dry-run")
            await self.wait(run, "done", "failed")
        self.assertIn("previous", desktop.RUNS)
        self.assertFalse(prior.cancel_requested.is_set())

    async def test_denial_does_not_open_or_schedule(self):
        with patch.object(email_skill, "plan", lambda goal: PLAN):
            run = desktop.start(GOAL, "live")
            await self.wait(run, "needs_confirmation")
            desktop.answer(run, False, run.confirmation["id"])
            await self.wait(run, "failed")
        self.assertFalse(self.opened)
        self.assertFalse(self.timers)

    async def test_unusable_plan_stops_without_driver(self):
        with patch.object(email_skill, "plan", lambda goal: None):
            run = desktop.start("open gmail and email nobody about invoice@example.com", "dry-run")
            await self.wait(run, "done", "failed")
        self.assertEqual(run.state, "failed")
        self.assertIsNone(run.process)
        self.assertEqual(self.opened, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
