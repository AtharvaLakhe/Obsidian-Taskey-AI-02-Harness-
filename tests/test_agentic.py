"""The agentic loop: stages move only on real run events, and episodic memory feeds the planner."""
import asyncio
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from harness import agentic, desktop  # noqa: E402

FAKE = [sys.executable, str(ROOT / "tests" / "fake_freefall.py")]


def statuses(run):
    return {k: v["status"] for k, v in run.stages.items()}


class MemoryTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(agentic, "MEMORY_FILE",
                                       Path(self.enterContext(tempfile.TemporaryDirectory())) / "m.jsonl"))

    def test_recall_finds_similar_goals_only(self):
        agentic.remember("open notepad and type a shopping list", "desktop", "achieved", "", 4, 12)
        agentic.remember("open spotify and play jazz", "desktop", "failed", "Spotify was not signed in", 3, 30)
        found = agentic.recall("open notepad and type a todo list")
        self.assertEqual([e["goal"] for e in found], ["open notepad and type a shopping list"])
        self.assertEqual(agentic.recall("book a flight to goa"), [])
        notes = agentic.lessons(agentic.recall("play jazz on spotify"))
        self.assertIn("failed", notes)
        self.assertNotIn("Spotify was not signed in", notes)
        self.assertNotIn("play jazz", notes)
        self.assertIn("for reference only", notes)

    def test_memory_is_capped(self):
        with patch.object(agentic, "MAX_EPISODES", 3):
            for i in range(5):
                agentic.remember(f"goal {i}", "desktop", "achieved", "", 1, 1)
        self.assertEqual([e["goal"] for e in agentic._episodes()], ["goal 2", "goal 3", "goal 4"])

    @unittest.skipUnless(sys.platform == "win32", "Windows account protection")
    def test_legacy_memory_migrates_and_preserves_unreadable_data(self):
        path = agentic.MEMORY_FILE
        path.write_text('{"goal":"open notepad","outcome":"achieved","engine":"desktop"}\n')
        self.assertEqual(len(agentic.recall("open notepad")), 1)
        self.assertNotIn(b"open notepad", path.read_bytes())
        agentic.remember("private test marker", "desktop", "failed", "details", 1, 1)
        self.assertNotIn(b"private test marker", path.read_bytes())
        self.assertEqual(len(agentic._episodes()), 2)
        damaged = path.read_bytes()[:-9]
        path.write_bytes(damaged)
        with self.assertRaises(OSError):
            agentic.remember("other", "desktop", "achieved", "", 1, 1)
        self.assertEqual(path.read_bytes(), damaged)

    @unittest.skipUnless(sys.platform == "win32", "Windows account protection")
    def test_invalid_legacy_lines_do_not_trigger_rewrite(self):
        raw = b'{"goal":"open notepad","outcome":"achieved","engine":"desktop"}\n{bad\n'
        agentic.MEMORY_FILE.write_bytes(raw)
        with self.assertRaises(OSError):
            agentic.remember("other", "desktop", "achieved", "", 1, 1)
        self.assertEqual(agentic.MEMORY_FILE.read_bytes(), raw)

    def test_no_plaintext_fallback(self):
        with patch("services.credentials.WINDOWS", False):
            agentic.remember("private", "desktop", "achieved", "", 1, 1)
            self.assertEqual(len(agentic.recall("private")), 1)
            self.assertFalse(agentic.MEMORY_FILE.exists())


class LoopTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.enterContext(patch.object(desktop, "freefall_command", lambda: FAKE))
        self.enterContext(patch.object(desktop, "ensure_config", lambda: None))
        self.enterContext(patch.object(desktop, "_active", None))
        self.enterContext(patch.object(desktop, "gemini_key", lambda: "test-key"))
        self.enterContext(patch.object(agentic, "MEMORY_FILE",
                                       Path(self.enterContext(tempfile.TemporaryDirectory())) / "m.jsonl"))
        desktop.RUNS.clear()

    async def wait(self, run, *states, timeout=15):
        for _ in range(int(timeout / 0.05)):
            if run.state in states:
                return
            await asyncio.sleep(0.05)
        self.fail(f"state stayed {run.state!r}, wanted {states}")

    async def closed(self, run):
        # The final state is set just before the loop is closed, so wait for that too.
        for _ in range(100):
            if run.stages["remember"]["status"] != "pending":
                return
            await asyncio.sleep(0.05)
        self.fail("the loop was never closed")

    async def test_live_goal_walks_the_loop_and_the_next_one_recalls_it(self):
        run = desktop.start("open notepad", "live")
        self.assertEqual(run.stages["understand"]["status"], "done")
        self.assertIn("No similar past goal", run.stages["recall"]["detail"])
        await self.wait(run, "done", "failed")
        await self.closed(run)
        self.assertEqual(run.state, "done")
        self.assertEqual(statuses(run), {"understand": "done", "recall": "done", "plan": "done", "act": "done",
                                         "monitor": "done", "evaluate": "done", "reflect": "skipped",
                                         "remember": "done"})
        self.assertEqual(len(run.snapshot()["stages"]), 8)
        self.assertEqual(agentic._episodes()[0]["outcome"], "achieved")

        launched = []
        real = desktop.subprocess.Popen

        def spy(args, **kwargs):
            launched.append(args)
            return real(args, **kwargs)

        with patch.object(desktop.subprocess, "Popen", spy):
            again = desktop.start("open notepad", "live")
            self.assertIn("1 similar past goal", again.stages["recall"]["detail"])
            await self.wait(again, "done", "failed")
            await self.closed(again)
        prompt = launched[0][launched[0].index("--text") + 1]
        self.assertIn("Notes from earlier similar goals", prompt)
        self.assertEqual(len(agentic._episodes()), 2)

    async def test_recovery_is_self_reflection(self):
        run = desktop.start("open notepad, then fixture stuck", "live")
        await self.wait(run, "done", "failed")
        await self.closed(run)
        self.assertEqual(run.state, "done")
        self.assertEqual(run.stages["reflect"]["status"], "done")
        self.assertEqual(run.stages["reflect"]["detail"], "Recovered after a retry")

    async def test_dry_run_and_stopped_runs_are_not_remembered(self):
        run = desktop.start("open notepad", "dry-run")
        await self.wait(run, "done", "failed")
        await self.closed(run)
        self.assertEqual(run.stages["remember"]["status"], "skipped")
        stopped = desktop.start("confirm send", "live")
        await self.wait(stopped, "needs_confirmation")
        await asyncio.to_thread(desktop.stop, stopped)
        await self.wait(stopped, "stopped")
        await self.closed(stopped)
        self.assertEqual(stopped.stages["evaluate"]["detail"], "Stopped by you")
        self.assertEqual(stopped.stages["remember"]["status"], "skipped")
        self.assertEqual(agentic._episodes(), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
