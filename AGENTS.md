# Project instructions

- Inspect the affected code, its callers, and the repository's conventions before editing. Trace the normal entry points and check which tests, fixtures, configuration, and interfaces the change affects.
- Challenge fragile or unnecessary approaches and explain the trade-offs. Verify claims against the repository or authoritative documentation. State when behavior cannot be confirmed.
- Consider security, performance, testability, scalability, and operational risk when choosing a solution.

## Ponytail

This project uses the repository-scoped guidance from [Ponytail](https://github.com/DietrichGebert/ponytail/blob/main/AGENTS.md).

- Deliver the smallest complete change. Keep the scope to the requested behavior and cover affected callers, tests, and fixtures.
- Prefer existing project code and conventions, then standard library or platform features, then dependencies already installed. Add new code or dependencies when those options cannot meet the requirement cleanly.
- Keep the implementation readable. Remove redundant code where appropriate and avoid speculative abstractions, settings, and extension points.
- Trace affected call sites and fix a bug at its shared cause. Preserve existing behavior and edge-case handling where the task does not require a change.
- Preserve trust-boundary validation, security, accessibility, and error handling that prevents data loss. Verify nontrivial changes with focused checks and add a regression test when existing coverage misses the behavior.
- Call out known limits, material risks, and verification gaps in the handoff.
