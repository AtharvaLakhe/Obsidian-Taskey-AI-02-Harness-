# Taskey desktop security design

Baseline 1.4.4. The release target is 1.4.5. See [SECURITY.md](../../../SECURITY.md) for current controls and limits.

## Intent and scope

Keep short, routine Windows goals automatic. Protect the user's account, data and ability to stop work when instructions come from a model, a page or previous runs. Make the signed Windows release and project checks reproducible. Keep the existing local FastAPI service, Edge app, React UI, freefall, Gemini and Olostep. The 1.4.5 release brief adds the Windows build, installed dry-run check, Vercel download page and version control push. No new hosted service or user accounts are needed.

## Approaches

- **Selected** · Keep dry run as the default. In live mode, use the driver's confirmation policy and the browser's sensitive-action checks. Full permission requires a deliberate selection for each live goal. This preserves hands-off routine work with less accidental carryover.
- Remove Full permission entirely. This gives more consistent checks at the cost of unattended workflows.
- Keep Full permission on by default. This is convenient but delegates ordinary new goals more authority than necessary.

The request sets security and usable automation as priorities. The selected approach keeps everyday automation and restricts approval to each goal.

## Boundaries

1. **Local session.** Bind to loopback. Deliver a fresh token in a no-store meta tag on each service launch. Use a header on private API calls and a query parameter for the event socket, screenshot images and booking summaries. Keep health and the page heartbeat open to the local window. Avoid logging private URLs. Reject untrusted origins, block framing, disable packaged API docs, suppress sensitive response caching and avoid returning rejected input. Preserve reload and clean exit. Development uses explicit loopback hosts and Vite origins and remains a trusted developer environment.
2. **Authority.** Treat a missed, stale, duplicated or late answer as a refusal. Match the pending confirmation to its run and action. Ignore saved Full permission preferences and clear them after each run. A preview must never drive the browser or open Gmail. Keep the separate travel checkout guard. The external desktop driver retains its own live controls.
3. **Browser and email.** Accept bounded browser commands. Restrict navigation to web URLs and keep form values and URL parameters out of page observations. Refuse credential entry. Require approval for recognized sensitive submissions in normal mode. For email use exact user-supplied recipients, validate model output, default to draft and stop if planning fails. Show the proposed recipients, content and timing before sending in normal mode. Never schedule from a draft or a stopped run. The email routing decisions below also apply in Full permission mode.
4. **Data.** Reuse Windows per-user DPAPI for episodic memory. Migrate bounded, valid legacy data atomically. Preserve unreadable files and report failure without writing plaintext. Use volatile memory where DPAPI is unsupported. Retain at most 200 episodes and send only structured outcomes from history to the planner. Pass only required environment variables to child processes. Keep secrets out of errors and checked-in artifacts.
5. **Files and updates.** Retain the 2 MiB document cap, bound expanded DOCX contents, PDF pages and extracted text. Check manifest fields, Ed25519 signature, version, exact size and SHA-256 before launching an installer. Remove incomplete downloads. Keep signing keys outside the repo.
6. **Maintenance.** Correct setup, cloud disclosures and claims in the README and environment template. Add a security policy, reporting path and repeatable automated checks with read-only CI permissions. Report remaining limits. Never include hidden reviewer instructions.

## Email decisions

These are conservative defaults proposed by the builder.

- Route recognized outgoing mail requests through the email flow before the general agents, including mixed goals. Stop with an explanation if an address, planner, or validated plan is missing. Reading an inbox can stay with the general agent.
- A reminder is never authority to send another email. Allow repeats only when the user clearly requests another send and gives a matching delay. Require one review of the content, recipients and schedule even with Full permission. Each repeat reuses only this approved content and keeps the normal driver's safeguards. Cancellation prevents pending timers from starting a new run.
- Keep the desktop window title synchronized with the native shutdown and installer checks. Test the real frontend title as well as older titles.

## Verification and limits

Exercise the above with local fixtures and temporary storage. Run Python regression tests, lint, TypeScript and frontend build, verify the existing signed installer independently of source changes, and check repository integrity. Exercise the packaged self-test and the installed dry run. No live messages, real desktop actions or production credentials in tests.

This cannot isolate a compromised Windows account, guarantee correct model behavior, encrypt third-party app history or prove an absence of defects. Report which checks ran, what was skipped, and whether the distributed build contains the changes. Exact module boundaries and implementation details remain with the builder.
