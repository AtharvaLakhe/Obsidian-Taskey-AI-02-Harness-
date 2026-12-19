"""Stand-in for `freefall run` in tests. Prints freefall 0.3.0's real line formats
and reads confirmations from stdin exactly as freefall does (piped stdin, any
answer other than y/yes is no). Injects nothing anywhere."""
import sys
import time

args = sys.argv[1:]
goal = args[args.index("--text") + 1] if "--text" in args else ""
live = "--live" in args
t0 = time.time()


def out(line: str, end: str = "\n") -> None:
    sys.stdout.write(f"[{time.time() - t0:8.3f}] {line}{end}" if line else end)
    sys.stdout.flush()


def ask(desc: str, reason: str) -> bool:
    if "--no-confirm" in args:
        return True
    sys.stdout.write(f"\n[confirm] {desc}  ({reason}). Run it? [y/N] ")
    sys.stdout.flush()
    answer = sys.stdin.readline()
    return answer.strip().lower() in {"y", "yes"}


prefix = "posted" if live else "would post"
out(f"freefall 0.3.0 | mode={'live' if live else 'dry-run'} | session fake")
out(f"task: {goal}")
out("turn 1: frame #1 age 100 ms -> fake")
out("cmd 1.1  press win")
out(f"  {prefix}: key_down(cmd=0x5b) key_up(cmd=0x5b)")
out("  gate: allow risk=0.00 (local, 0 ms) | total=10 ms")

current = goal.splitlines()[0] if goal else ""
if "fixture stuck" in current and "Recovery:" not in goal:
    out("result: stuck after 1 turn(s), 1 command(s) [repeated action]")
    sys.exit(1)

if "fixture ask" in current and "User update:" not in goal:
    out("result: asked after 1 turn(s), 1 command(s): What did you see?")
    sys.exit(0)

if "pipelined" in goal:
    # Replays the first real live run: the model wrote both lines before the first
    # ran, so cmd 1.3 is printed BEFORE cmd 1.2's confirmation and posted/gate lines.
    out('cmd 1.2  type "Hello\\n"')
    out('cmd 1.3  done "Task completed"')
    if live and not ask('type "Hello\\n"', "the focused element is unknown"):
        out('  DENIED type "Hello\\n": declined by user')
    else:
        out(f"  {prefix}: unicode('Hello') key_down(return) key_up(return)")
        out("  gate: confirm risk=0.00 (local, 0 ms) [the focused element is unknown] | total=12 ms")
    out("  gate: allow | total=13 ms")
    out("result: done after 1 turn(s), 3 command(s): Task completed")
    sys.exit(0)

if "confirm" in current or "hang" in current:
    out('cmd 1.2  type "hi\\n"')
    if live and not ask('type "hi\\n"', "multiline text presses Return"):
        out('  DENIED type "hi\\n": declined by user')
        out("result: stopped after 1 turn(s), 2 command(s) [declined]")
        sys.exit(0)
    out(f"  {prefix}: unicode('hi')")
    out("  gate: confirm risk=0.00 (local, 0 ms) [multiline text presses Return] | total=12 ms")

if "unverified" in goal:
    out("result: unverified after 1 turn(s), 2 command(s); model claimed: email sent")
    out("  why: the screen did not change after the last command")
else:
    out('cmd 1.3  done "finished"')
    out("  gate: allow | total=13 ms")
    out("result: done after 1 turn(s), 3 command(s): finished")
