"""Desktop harness: freefall's step stream, the confirmation relay and stopping.

Uses tests/fake_freefall.py instead of freefall, so nothing touches the real
keyboard, mouse or screen.
"""
import asyncio
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from fastapi import HTTPException  # noqa: E402

from harness import agentic, desktop  # noqa: E402
from services.events import bus  # noqa: E402

FAKE = [sys.executable, str(ROOT / "tests" / "fake_freefall.py")]


class DesktopTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(desktop, "freefall_command", lambda: FAKE))
        self.enterContext(patch.object(desktop, "ensure_config", lambda: None))
        self.enterContext(patch.object(desktop, "_active", None))
        self.enterContext(patch.object(desktop, "gemini_key", lambda: "test-key"))
        self.enterContext(patch.object(agentic, "MEMORY_FILE", Path(self.enterContext(tempfile.TemporaryDirectory())) / "memory.jsonl"))
        desktop.RUNS.clear()

    async def asyncTearDown(self):
        for run in list(desktop.RUNS.values()):
            await asyncio.to_thread(desktop.stop, run)

    async def wait(self, run, *states, timeout=15):
        for _ in range(int(timeout / 0.05)):
            if run.state in states:
                return
            await asyncio.sleep(0.05)
        self.fail(f"state stayed {run.state!r}, wanted {states}")

    def events(self, run, name):
        return [e for e in bus.history(run.goal_id) if e.event_type == name]

    def test_api_requires_precise_approval(self):
        with self.assertRaises(ValueError):
            desktop.Answer(approve=True)
        with self.assertRaises(ValueError):
            desktop.Answer(approve="yes", confirmation_id=1)
        with self.assertRaises(ValueError):
            desktop.GoalRequest(goal="start", mode="live", full_permission="yes")

    async def test_dry_run_steps_and_model_claim(self):
        run = desktop.start("open notepad", "dry-run")
        await self.wait(run, "done", "failed")
        self.assertEqual(run.state, "done")
        self.assertEqual([s.command for s in run.steps], ["press win", 'done "finished"'])
        self.assertFalse(any(s.posted for s in run.steps), "dry-run must never report posted input")
        self.assertEqual(run.result, "finished")
        await asyncio.sleep(0.1)
        done = self.events(run, "goal_done")
        self.assertEqual(len(done), 1)
        self.assertIn("Dry run - nothing was done. Taskey reports: finished", done[0].message)

    async def test_confirmation_is_relayed_and_approved_only_by_the_user(self):
        run = desktop.start("confirm send", "live")
        await self.wait(run, "needs_confirmation")
        self.assertEqual(run.confirmation["action"], 'type "hi\\n"')
        self.assertEqual(run.confirmation["reason"], "multiline text presses Return")
        # Taskey must not answer on its own: it stays waiting.
        await asyncio.sleep(0.5)
        self.assertEqual(run.state, "needs_confirmation")
        desktop.answer(run, True, run.confirmation["id"])
        await self.wait(run, "done", "failed")
        self.assertEqual(run.state, "done")
        typed = next(s for s in run.steps if s.command.startswith("type"))
        self.assertTrue(typed.posted)
        self.assertEqual(typed.gate, "confirm")
        await asyncio.sleep(0.1)
        self.assertEqual(len(self.events(run, "goal_confirmation_required")), 1)
        self.assertTrue(self.events(run, "goal_confirmation_answered")[0].data["approved"])

    async def test_results_follow_execution_order_not_print_order(self):
        # Regression for the first live run: the typing step was reported as not sent
        # (and `done` as sent) because results went to the newest cmd line.
        run = desktop.start("pipelined", "live")
        await self.wait(run, "needs_confirmation")
        self.assertEqual(run.confirmation["step_id"], "1.2")
        self.assertTrue(run.confirmation["target_unknown"])
        desktop.answer(run, True, run.confirmation["id"])
        await self.wait(run, "done", "failed")
        steps = {s.id: s for s in run.steps}
        self.assertTrue(steps["1.2"].posted, "the typed text was sent and must say so")
        self.assertEqual(steps["1.2"].gate, "confirm")
        self.assertFalse(steps["1.3"].posted, "'done' posts nothing")
        self.assertEqual(steps["1.3"].gate, "allow")
        self.assertEqual(run.pending, [])

    async def test_pipelined_denial_marks_the_right_step(self):
        run = desktop.start("pipelined", "live")
        await self.wait(run, "needs_confirmation")
        desktop.answer(run, False, run.confirmation["id"])
        await self.wait(run, "needs_input")
        steps = {s.id: s for s in run.steps}
        self.assertEqual(steps["1.2"].outcome, "denied")
        self.assertFalse(steps["1.2"].posted)
        self.assertEqual(steps["1.3"].outcome, "")

    async def test_denied_confirmation_sends_nothing(self):
        run = desktop.start("confirm send", "live")
        await self.wait(run, "needs_confirmation")
        desktop.answer(run, False, run.confirmation["id"])
        await self.wait(run, "needs_input")
        self.assertEqual(run.result_status, "declined")
        typed = next(s for s in run.steps if s.command.startswith("type"))
        self.assertFalse(typed.posted)
        self.assertEqual(typed.outcome, "denied")

    async def test_answering_when_nothing_is_pending_is_refused(self):
        run = desktop.start("open notepad", "dry-run")
        await self.wait(run, "done", "failed")
        with self.assertRaises(HTTPException) as err:
            desktop.answer(run, True, None)
        self.assertEqual(err.exception.status_code, 409)

    async def test_answer_without_a_driver_process_is_refused_cleanly(self):
        run = desktop.GoalRun(goal_id="g_noproc", goal="test", mode="live", milestones=["test"],
                              engine="desktop", model="gemini:test")
        run.state = "needs_confirmation"
        run.confirmation = {"id": 1, "action": "click Send", "reason": "sends the email",
                            "step_id": "1.1", "target_unknown": True,
                            "asked_at": datetime.now(timezone.utc).isoformat(), "expires_in_s": 60}
        with self.assertRaises(HTTPException) as err:
            desktop.answer(run, True, 1)
        self.assertEqual(err.exception.status_code, 409)
        self.assertEqual(run.state, "needs_confirmation")
        self.assertIsNotNone(run.confirmation)

    async def test_stop_handles_a_driver_that_cannot_be_terminated(self):
        run = desktop.GoalRun(goal_id="g_unstoppable", goal="test", mode="live", milestones=["test"],
                              engine="desktop", model="gemini:test")
        run.state = "running"
        run.process = Mock()
        run.process.poll.return_value = None
        run.process.stdin = None
        run.process.terminate.side_effect = OSError("access denied")
        run.process.kill.side_effect = OSError("access denied")
        run.process.wait.side_effect = desktop.subprocess.TimeoutExpired("freefall", 5)
        await asyncio.to_thread(desktop.stop, run)
        self.assertEqual(run.state, "stopped")

    async def test_completed_update_with_no_milestones_finishes_cleanly(self):
        self.enterContext(patch.object(desktop, "_loop", asyncio.get_running_loop()))
        run = desktop.GoalRun(goal_id="g_empty", goal="Do the thing", mode="dry-run",
                              milestones=[], engine="desktop", model="gemini:test")
        run.state = "needs_input"
        desktop.RUNS[run.goal_id] = run
        await desktop.continue_goal(run.goal_id, desktop.Clarification(completed=True))
        self.assertEqual(run.state, "done")
        self.assertEqual(run.result_status, "done")

    async def test_one_goal_at_a_time(self):
        run = desktop.start("hang here", "live")
        await self.wait(run, "needs_confirmation")
        with self.assertRaises(HTTPException) as err:
            desktop.start("second goal", "dry-run")
        self.assertEqual(err.exception.status_code, 409)

    async def test_stop_ends_the_run_and_declines_the_pending_question(self):
        run = desktop.start("hang here", "live")
        await self.wait(run, "needs_confirmation")
        await asyncio.to_thread(desktop.stop, run)
        await self.wait(run, "stopped")
        self.assertIsNone(run.confirmation)
        for _ in range(100):
            if run.process.poll() is not None:
                break
            await asyncio.sleep(0.05)
        self.assertIsNotNone(run.process.poll(), "freefall process must exit on stop")
        typed = next(s for s in run.steps if s.command.startswith("type"))
        self.assertFalse(typed.posted)

    async def test_stop_while_email_waits_for_review_releases_the_desktop(self):
        from harness import email_skill
        plan = email_skill.EmailPlan(to=["a@b.com"], subject="Hi", body="Hello", send=True)
        self.enterContext(patch.object(email_skill, "plan", lambda goal: plan))
        self.enterContext(patch.object(email_skill, "open_compose", lambda p: None))
        self.enterContext(patch.object(desktop.time, "sleep", lambda s: None))
        run = desktop.start("Send an email to a@b.com saying hello", "live")
        await self.wait(run, "needs_confirmation")
        self.assertEqual(run.confirmation["action"], 'Send a@b.com: "Hi"')
        await asyncio.to_thread(desktop.stop, run)
        await self.wait(run, "stopped")
        await asyncio.sleep(0.1)
        self.assertEqual(run.state, "stopped")
        self.assertIsNone(desktop._active, "the single-goal lock must be released")
        self.assertEqual(len(self.events(run, "goal_stopped")), 1)
        # A second stop or finish must not publish the end twice.
        await asyncio.to_thread(desktop.stop, run)
        await asyncio.to_thread(desktop._finish, run, None)
        await asyncio.sleep(0.02)
        self.assertEqual(len(self.events(run, "goal_stopped")), 1)
        # Another goal can start right away.
        next_run = desktop.start("open notepad", "dry-run")
        await self.wait(next_run, "done", "failed")
        self.assertEqual(next_run.state, "done")

    async def test_stop_while_email_waits_for_gmail_releases_the_desktop(self):
        import threading
        from harness import email_skill
        entered, release = threading.Event(), threading.Event()
        plan = email_skill.EmailPlan(to=["a@b.com"], subject="Hi", body="Hello", send=True)

        def slow_open(_plan):
            entered.set()
            release.wait(2)

        self.enterContext(patch.object(email_skill, "plan", lambda goal: plan))
        self.enterContext(patch.object(email_skill, "open_compose", slow_open))
        self.enterContext(patch.object(desktop.time, "sleep", lambda s: None))
        run = desktop.start("Send an email to a@b.com saying hello", "live")
        await self.wait(run, "needs_confirmation")
        desktop.answer(run, True, run.confirmation["id"])
        for _ in range(300):
            if entered.is_set():
                break
            await asyncio.sleep(0.01)
        self.assertTrue(entered.is_set(), "email flow never reached the compose step")
        stopper = asyncio.create_task(asyncio.to_thread(desktop.stop, run))
        await asyncio.sleep(0.05)
        release.set()
        await stopper
        await self.wait(run, "stopped")
        self.assertEqual(run.state, "stopped")
        self.assertIsNone(desktop._active)

    async def test_unverified_result_is_not_reported_as_done(self):
        run = desktop.start("unverified email", "live")
        await self.wait(run, "needs_input")
        self.assertEqual(run.result_status, "unverified")
        self.assertEqual(run.result, "email sent")
        self.assertIn("screen did not change", run.error)

    async def test_stuck_milestone_retries_without_replaying_prior_tasks(self):
        run = desktop.start('open notepad, then fixture stuck, then search for "this then that"', "live")
        await self.wait(run, "done", "failed")
        self.assertEqual(run.state, "done")
        self.assertEqual(len(run.completed), 3)
        self.assertEqual(run.milestones[-1], 'search for "this then that"')
        self.assertEqual(run._attempt, 4)

    async def test_clarification_resumes_current_milestone_and_keeps_completed_work(self):
        run = desktop.start("open notepad, then fixture ask, then open chrome", "live")
        await self.wait(run, "needs_input")
        self.assertEqual(run.question, "What did you see?")
        self.assertEqual(run.completed, ["finished"])
        await desktop.continue_goal(run.goal_id, desktop.Clarification(text="Notepad is open."))
        await self.wait(run, "done")
        self.assertEqual(len(run.completed), 3)
        self.assertEqual(run._attempt, 4)

    async def test_full_permission_covers_multi_task_goals(self):
        # User decision: Full permission carries on through every task without asking.
        run = desktop.start("open notepad then confirm send then open chrome", "live", full_permission=True)
        self.assertTrue(run.full_permission)
        await self.wait(run, "done", "failed")
        self.assertEqual(run.state, "done")
        self.assertEqual(len(run.completed), 3)
        self.assertFalse(self.events(run, "goal_confirmation_required"))

    async def test_stale_confirmation_answers_are_refused(self):
        run = desktop.start("open notepad then confirm send then open chrome", "live")
        await self.wait(run, "needs_confirmation")
        with self.assertRaises(HTTPException):
            desktop.answer(run, True, run.confirmation["id"] + 1)
        self.assertEqual(len(run.completed), 1)
        desktop.answer(run, True, run.confirmation["id"])
        await self.wait(run, "done")
        self.assertEqual(len(run.completed), 3)

    async def test_live_mode_passes_explicit_consent_flags_only_when_asked(self):
        captured = []
        real = desktop.subprocess.Popen

        def spy(args, **kwargs):
            captured.append(args)
            return real(args, **kwargs)

        with patch.object(desktop.subprocess, "Popen", spy):
            run = desktop.start("open notepad", "dry-run")
            await self.wait(run, "done", "failed")
            run = desktop.start("open notepad", "live")
            await self.wait(run, "done", "failed")
        self.assertNotIn("--live", captured[0])
        self.assertIn("--live", captured[1])
        self.assertIn("--yes-live", captured[1])
        self.assertNotIn("--no-confirm", captured[1])

    async def test_full_permission_turns_questions_off_only_for_live(self):
        captured = []
        real = desktop.subprocess.Popen

        def spy(args, **kwargs):
            captured.append(args)
            return real(args, **kwargs)

        with patch.object(desktop.subprocess, "Popen", spy):
            run = desktop.start("open notepad", "dry-run", full_permission=True)
            await self.wait(run, "done", "failed")
            self.assertFalse(run.full_permission)
            run = desktop.start("open notepad", "live", full_permission=True)
            await self.wait(run, "done", "failed")
            self.assertTrue(run.snapshot()["full_permission"])
        self.assertNotIn("--no-confirm", captured[0])
        self.assertIn("--no-confirm", captured[1])


if __name__ == "__main__":
    unittest.main(verbosity=2)
