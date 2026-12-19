# Security and privacy

This policy covers the Taskey 1.4.5 Windows desktop client. For a private report, use the repository’s private security reporting option if available, or contact its maintainer directly. Include the version, Windows version, expected result and a minimal reproduction with synthetic data. Redact keys, local URLs with tokens, screenshots, personal details and message content.

## What leaves the PC

| Feature | Data and destination |
| --- | --- |
| Desktop automation | Gemini can receive goals and screenshots, including in dry run. The desktop driver gets the planner key. |
| Browser control | Gemini receives goals and page observations such as titles and control labels. Websites receive navigation and form input in live mode. |
| Email | Gemini drafts the message. Gmail receives the recipient, subject and body in a compose URL. Browser history can retain these values. |
| Optional recovery | OCR.space receives a foreground window image when recovery is enabled for that goal and used. |
| Travel | The travel model defaults to local Ollama. Search requests can go to Olostep, providers, map and location services. A booking form may receive profile details. |
| Updates | Taskey requests version metadata and installer bytes from the release site. |

## Local controls and limits

- The packaged API binds to loopback. A fresh token is required on API calls and event sockets except health and window heartbeats. The no-store start page supplies it. Image, summary and socket URLs can contain it. Keep these links private. A process able to read the local page can obtain the same token. Source development runs without this check. Never expose the service through a public proxy.
- The installed app uses [Windows DPAPI](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) for saved provider keys, the traveller profile and goal memory. This protects data under the Windows account. Software running as that user may still access it.
- At startup Taskey attempts to move Gemini, Olostep and OCR.space keys from the installed app’s .env into Windows storage. A failed save, an existing protected key or a locked file can leave an entry in .env. Keep that file private. Source environment files and other settings remain plaintext.
- Memory retains up to 200 outcomes. Valid legacy history migrates when accessed. Unreadable history is preserved. The planner receives a summary of similar outcomes. Taskey does not encrypt the entire machine, desktop driver output, browser history, local screenshots or all caches. Review files under the Taskey directory in Local App Data before sharing diagnostics.
- Keep Full permission off when browsing untrusted pages. Text on a page can influence a model. The browser checks recognized sensitive actions, target changes and credential fields. Those checks cannot determine every consequence of a click or prevent a change after the last check.
- The trip upload limit is 2 MiB. Word documents may expand to 16 MiB across 512 entries. PDFs are limited to 100 pages. The parser retains up to 20,000 characters. Treat untrusted files carefully.
- Updates require a newer release, Ed25519 verification against the bundled public key, the expected size and SHA-256. The Windows installer has no Authenticode publisher certificate. Only the publisher holds the release signing key. No signing material belongs in a pull request or CI job.

## Verification

Run the commands in [the README](README.md#run-from-source) on Windows. The tests use fixtures for provider calls, browser actions and outgoing mail. The Windows build runs the frozen self-test before packaging and again against the signed release metadata. Publish only the contents of release/public and verify the published download against the signed metadata.
