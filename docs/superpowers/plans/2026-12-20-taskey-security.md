# Taskey Security Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal** · Preserve the existing automation features while protecting private data and user decisions.

**Architecture** · Centralize checks at the FastAPI boundary, agent action handlers and Windows storage boundary. Verify the complete local release before installation.

**Tech stack** · Python 3.12, FastAPI, pywin32, cryptography, React and TypeScript.

**Spec** · [Approved security design](../specs/2026-12-20-taskey-security-design.md)

## Global constraints

Keep the 1.4.4 features, the 2 MiB upload limit, 200 episodes, existing providers and signed update protocol. Use synthetic data, local browser fixtures and temporary storage. The 1.4.5 release brief authorizes installation, an installed dry run, deployment of the signed build and a Git push. Do not run live goals.

## Review focus

- Reload in the same desktop window must retain its session. A new service instance rejects stale sessions.
- A corrupted memory file must survive a failed write unchanged.
- Denying a send or cancelling a timer must prevent dispatch.
- A delayed browser confirmation cannot authorize a changed target.
- Truncated and oversized downloads must leave no runnable partial installer.

## 1. Private desktop session

- [x] Add HTTP and socket checks in tests/test_security.py and title regression in tests/test_desktop_lifecycle.py. Assert 403 for missing session, 200 for an authenticated reload, refusal after rotation and no validation input echo.
- [x] Implement the per-launch token and loopback checks in backend/services/local_session.py, backend/main.py and backend/desktop.py. Preserve profile isolation, signals and second launch. Match the current window in backend/services/window_lifetime.py and release/CloseTaskey.cs.
- [x] Run `python -m unittest discover -s tests -p "test_*lifecycle.py"` and the security tests. Require both to pass.

## 2. Local data

- [x] Extend tests/test_agentic.py and tests/test_security.py. Assert DPAPI round-trip, no plaintext on disk, no raw goal in lessons, preserved unreadable file and no unrelated keys in the child environment.
- [x] Implement bounded atomic migration in backend/harness/agentic.py and Windows protection helpers in backend/services. Apply child_env() to explicit child launches and pass the active planner key only to its driver.
- [x] Run the agentic and security test modules. Require all checks to pass.

## 3. Permissions and actions

- [x] Add denial, stale approval, reminder, cancellation, changed element, dry run and invalid command cases to tests/test_{desktop,email_skill,browser_agent}.py.
- [x] Update frontend/src/screens/{HarnessHome,GoalScreen}.tsx and backend/harness/{desktop,email_skill,browser_agent}.py. Require exact confirmation IDs, explicit live permissions, and approval of scheduled mail. Preserve valid drafts, approved sends and intentionally scheduled repeats.
- [x] Run those three modules and the frontend build. Check both live and dry-run behavior with fake drivers.

## 4. Files and releases

- [x] Add archive and page bounds in tests/test_trip.py and malformed metadata and partial cleanup tests in tests/test_updates.py.
- [x] Update backend/services/{documents,updates}.py. Reject expanded files over limits, validate the signed manifest and delete failed partial downloads.
- [x] Run both test modules, then independently compare the signed version, size and digest to the existing local installer.

## 5. Maintainability and acceptance

- [x] Align README.md, SECURITY.md, .gitignore and .env.example with actual behavior. Add a least-privilege verification workflow and a private-file check.
- [x] Run `npm run lint --prefix frontend`, `npm run build --prefix frontend`, `python -m unittest discover -s tests`, `git fsck --full`, and `git diff --check`. Report failures, skips and pre-existing warnings.
- [x] Build locally and run the packaged self-test where supported. Review each change against the design and commit only scoped files. Keep unrelated working-tree changes untouched.
