<p align="center">
  <img src="docs/assets/hero.svg" alt="Taskey: describe a goal and agents carry it out on your Windows desktop" width="100%">
</p>

<p align="center">
  <a href="https://github.com/AtharvaLakhe/Obsidian-Taskey-AI-02-Harness-/actions/workflows/checks.yml"><img alt="Checks" src="https://github.com/AtharvaLakhe/Obsidian-Taskey-AI-02-Harness-/actions/workflows/checks.yml/badge.svg"></a>
  <img alt="Version 1.4.6" src="https://img.shields.io/badge/version-1.4.6-123c40?style=flat-square">
  <img alt="Windows 10 and 11" src="https://img.shields.io/badge/Windows-10%20%7C%2011-123c40?style=flat-square&logo=windows&logoColor=white">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-123c40?style=flat-square&logo=python&logoColor=white">
  <img alt="React 19" src="https://img.shields.io/badge/React-19-123c40?style=flat-square&logo=react&logoColor=white">
  <img alt="Planner: Gemini" src="https://img.shields.io/badge/planner-Gemini-ff925f?style=flat-square&logo=googlegemini&logoColor=white">
</p>

<p align="center">
  <a href="https://taskey-travel.vercel.app"><b>Download for Windows</b></a> ·
  <a href="docs/ARCHITECTURE.md">Architecture</a> ·
  <a href="SECURITY.md">Security and privacy</a> ·
  <a href="docs/API_CONTRACT.md">API contract</a>
</p>

**Taskey is a desktop agent harness for Windows.** Describe a goal in plain language, and Taskey works toward it on your own desktop, in your browser or in Gmail. Each run follows a visible agentic loop: understand, recall, plan, act, monitor, evaluate, reflect and remember. Travel planning is built in as a multi-agent skill.

> *"Go through Brave, open Gmail, write my friend a love poem and send it. Send it again in 10 minutes."*
> Taskey writes the poem with Gemini, opens Gmail with it filled in, presses Send, and schedules the repeat.

## Highlights

| | |
|---|---|
| **One goal, the right agent** | Each goal goes to the freefall desktop agent, the browser-harness Chrome agent or the Gmail email agent. Gemini plans every step. |
| **Agentic AI loop** | Every stage is driven by a real run event and shown live, from goal understanding to memory update. |
| **Episodic memory** | Finished goals are saved, encrypted for your Windows account. Similar past goals guide the planner. |
| **Multi-agent travel** | An orchestrator runs research, geographic, financial, decision and verification agents. Trip planning runs leg, stay and budget agents in parallel. |
| **Safe by construction** | Never pays or books. Never bypasses captcha, OTP or login. Keys are encrypted with DPAPI, the local API needs a per-launch token, and updates are signed with Ed25519. |

## See it work

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/1.2.0/harness-home-1440x900.png" alt="Taskey home: type a goal and choose dry run or live"></td>
    <td width="50%"><img src="docs/screenshots/1.2.0/goal-run-email-done-1440x900.png" alt="A finished email goal with every step listed"></td>
  </tr>
  <tr>
    <td><b>State a goal.</b> Choose a dry run to preview, or Live to act on your desktop.</td>
    <td><b>Follow every step.</b> Each action, its safety decision and the final result.</td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/1.2.0/agent-tray-goal-1440x900.png" alt="The agent tray streaming live agent events"></td>
    <td><img src="docs/screenshots/1.2.0/trip-screen-legs-fixture-1440x900.png" alt="A multi-city trip with legs and stays planned in parallel"></td>
  </tr>
  <tr>
    <td><b>Watch the agents.</b> The agent tray streams what each agent is doing.</td>
    <td><b>Plan a whole trip.</b> One agent per journey and per stay, in parallel.</td>
  </tr>
</table>

## How it works

<p align="center">
  <img src="docs/assets/agentic-loop.svg" alt="The agentic loop: understand, recall, plan, safety gate, act, monitor, evaluate, then reflect and retry or remember the result" width="100%">
</p>

| Stage | What happens | Where |
|---|---|---|
| 1 Understand | The goal router picks the agent and splits "A then B" into ordered tasks. | `harness/desktop.py` |
| 2 Recall | Similar past goals come back from episodic memory as notes for the planner. | `harness/agentic.py` |
| 3 Plan | Gemini chooses each next move from the live screen or page. | `harness/desktop.py`, `browser_agent.py` |
| Safety gate | Risky actions wait for your approval unless Full permission is on. | `harness/desktop.py` |
| 4 Act | The desktop, browser or email agent carries out the move. | `harness/` |
| 5 Monitor | A fresh screenshot or page snapshot after every action. | `harness/desktop.py`, `browser_agent.py` |
| 6 Evaluate | Achieved: remember it. Not yet: plan the next turn. | `harness/desktop.py` |
| 7 Reflect | When stuck, take a fresh look and retry another way, or ask you. | `harness/desktop.py` |
| 8 Remember | The outcome and any failure reason are saved for next time. | `harness/agentic.py` |

Every agent and key component, with its exact file and function, is listed in **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

## Quick start

**Use it.** [Download the installer](https://taskey-travel.vercel.app), then run Taskey from Start. On first launch, add a [Gemini key](https://aistudio.google.com/apikey) for desktop and browser goals, and an optional [Olostep key](https://www.olostep.com/auth/) for live travel search.

**Build it.** Use Python 3.12, uv, Node 24 and PowerShell 7. Browser control uses the optional browser-harness executable and Chrome. Keep development ports on loopback. Create a private root `.env` from the example if desired.

```powershell
uv venv --python 3.12 .venv
uv pip install -r backend/requirements.txt
.venv/Scripts/python -m playwright install chromium
npm ci --prefix frontend
pwsh scripts/install_freefall.ps1
.venv/Scripts/python backend/main.py
```

In a second terminal, run `npm run dev --prefix frontend` and open the printed local URL. Restart any pre-existing backend process after updating the source. Vite proxies the API and WebSocket to port 8000. The packaged desktop app has its own port 48732 and profile.

```powershell
.venv/Scripts/python tests/test_checkout_guard.py
.venv/Scripts/python -m unittest discover -s tests
npm run lint --prefix frontend
npm run build --prefix frontend
```

## Tech stack

| Layer | Built with |
|---|---|
| Desktop app | Microsoft Edge app mode, PyInstaller, Inno Setup, signed update feed |
| Backend | Python 3.12, FastAPI, WebSocket event bus, Windows DPAPI |
| Agents | Gemini (planning, structured output, computer-use grounding), [freefall](https://github.com/walidboulanouar/freefall) (desktop input), browser-harness (Chrome over CDP) |
| Travel | DeepSeek Harness over a local Ollama model, Olostep, Playwright |
| Frontend | React 19, TypeScript, Vite, Tailwind CSS, Motion |
| Quality | `unittest` suite with a fake desktop driver, ESLint, Windows CI on GitHub Actions |

## Using Taskey

### Desktop goals

For multi-task live goals, use “then” or “after that” between tasks. Taskey tracks the order and continues after each task reports completion. When the driver gets stuck, Taskey checks a fresh screen and retries the current task once. If the action may already have run, Taskey asks you to check the result before proceeding. You can finish a task yourself and mark it complete so the run can continue.

On first launch, connect [Gemini](https://aistudio.google.com/apikey) for desktop and browser goals and [Olostep](https://www.olostep.com/auth/) for live travel searches. You can skip each key and the tutorial. Settings lets you connect later. Taskey remembers completion in the current browser profile.

Taskey drives the desktop through [freefall](https://github.com/walidboulanouar/freefall) 0.3.0 (MIT), which watches the screen and posts input. freefall runs in its own virtual environment because it pins every dependency; Taskey starts its command line and never imports it. Install it with `pwsh scripts/install_freefall.ps1`.

Desktop and browser goals use Gemini. Set the Gemini key in **API keys**. The planner can receive your goal, screen images, web page labels, or an email you want drafted. Keep sensitive windows closed. Travel planning uses the separate local Ollama configuration by default. Olostep handles web research for travel. See [security and privacy](SECURITY.md) for what is stored and transmitted.

- **Live** runs on your real desktop. Check the target window and the proposed action before approving. A confirmation expires after 60 seconds.
- **Full permission** applies to one live goal and can allow sending, deleting and submitting without another prompt.
- **Email** uses recipients in your request. Review the message and any repeat times. Scheduled sends require review even with Full permission. A reminder alone authorizes no repeat. Keep Taskey running for a scheduled email and use the goal screen to cancel pending sends.
- **Stop** ends the current goal. The desktop driver also supports pressing Esc twice. Review the result in the target app before relying on the model's report.

### Travel skill

Travel is one skill inside the harness: **Ask Taskey** for hotels, flights and trains, and a trip planner that reads a list of places from a `.txt`, `.md`, `.pdf` or `.docx` file.

Hotel searches show up to three distinct recommendations. Balanced favors guest reviews and hotel class among eligible stays; Cheapest emphasizes price. Taskey checks Booking.com directly and uses Google Hotels to compare full-stay prices from selected booking sites. A live search takes up to five Olostep requests. Taskey checks the provider label against an exact list of HTTPS hosts and skips unknown providers. This cannot guarantee the legitimacy of a listing; always check the final website, price and room terms. The airport option requires a reported or calculated distance of at most 5 km; calculated distances are straight-line estimates.

The trip planner keeps the document's order of places, checks that every place it extracts appears in the document, and computes dates in code. Each transport leg and each city's stay is searched by its own agent in parallel. Flights are ixigo calendar fares for the exact day. Trains use the route's starting class fare; a route with no published fare shows no price.

Connect Olostep in API keys to search travel providers. Windows encrypts the saved key for the current user. The source server can read a private .env file and keeps keys entered through the UI in memory. No shared key ships in the installer.

### Booking

Taskey does not pay or book. For a direct Booking.com stay it opens the real listing in a private browser window, selects the room, fills the guest form from your traveller profile, moves to Booking.com's payment step and stops there with nothing entered. You pay in that window.

- The traveller profile (name, email, phone, gender, date of birth, nationality) is set in Settings and encrypted for your Windows user. It has no field for card, UPI or bank details.
- The automation may press only two declared buttons, at the step where each belongs: the room table's "I'll reserve" and "Next: Final details". Any other button, or the same button with different wording, hands the window to you.
- Fields are filled by their standard autocomplete type. Card, password, OTP and document fields are never filled.
- "At the payment page" is claimed only when the page is on Booking.com, shows payment wording or card fields, and shows a Complete booking or Pay control. Otherwise the window is handed to you.
- Captchas, logins and OTPs are handed to you, never bypassed.
- Flights and trains open the official booking page for the chosen option. Flight sites ask for an OTP login and Indian train tickets need your IRCTC login, so you continue from there.

## Repository layout

<details>
<summary>Show the folder map</summary>

```
backend/
  main.py              FastAPI app, local-only security, WebSocket events
  desktop.py           Windows launcher (Edge app mode, port 48732)
  harness/             Desktop harness agents: desktop.py (router + freefall),
                       browser_agent.py, email_skill.py, agentic.py (loop + memory),
                       runtime.py (local LLM runtime for travel)
  workflows/           Travel agents: orchestrator.py (orchestrator + 5 agents), trip.py
  automation/          Checkout agent and its guard (stops at the payment page)
  services/            Event bus, credentials (DPAPI), profile, updates, Olostep, ask router
  providers/           Booking.com, Google Hotels and travel data adapters
frontend/src/          React UI: screens/, components/, stores/, services/
tests/                 unittest suite (fake freefall driver; no real desktop input)
release/               Windows build, Inno Setup installer, release signing
download/              Download site served from Vercel
docs/                  Architecture, API contract, README art; history/ holds earlier notes
scripts/               freefall installer and provider probes used in development
```

</details>

## For maintainers

<details>
<summary>Desktop lifecycle</summary>

Edge opens a versioned URL on the same local origin so an upgrade bypasses cached copies of the old start page and keeps saved data. Both `/` and `/index.html` serve the desktop title and page signal with caching disabled. If the log reports a startup timeout without a window or page signal, check that the loaded page matches the installed version.

The desktop service tracks native Taskey windows, including minimized windows. An independent page signal covers environments where Windows cannot expose the window title. Search sockets and health checks no longer control shutdown. Closing the last window starts a two-second grace period. Brief health failures preserve the current form, and longer outages display a retry action. A bounded local log at `%LOCALAPPDATA%\Taskey\desktop.log` records startup and shutdown events without credentials or search details.

Setup runs a temporary .NET Framework helper before checking for locked files. It requests window closure only in Taskey’s Edge profile and waits for the matching installed executable in the current Windows session. If a legacy backend stays behind after its windows close, the helper stops only that executable. Cancel any stuck older setup and launch the new installer from the download page.

</details>

<details>
<summary>Release a Windows update</summary>

1. Keep the original Ed25519 key at `~/.taskey-release/signing.key` or set `TASKEY_RELEASE_KEY` to its private backup path. Back it up separately from the project. Existing installations only accept manifests signed by the key matching `backend/services/update.pub`. The one-time initialization in `release/sign.py` is only for a new distribution.
2. Increment `VERSION` in `backend/services/updates.py` and update the download link, release number and notes in `download/index.html`. Keep the site origin stable.
3. The Windows build uses the .NET Framework 4.x C# compiler for the setup helper. From the repository root, build with `uv pip install pyinstaller==6.22.3` and `pwsh -File release/build.ps1`. This checks the compiler archive, packages assets and the local server, builds a per-user Inno Setup installer and signs the release metadata. Review the files in `release/public` and remove obsolete builds before publishing.
4. Run `.cache/dist/Taskey/Taskey.exe --self-test release/public/latest.json | Out-Null` and require a zero exit code. Run the tests again. Test normal setup and upgrade on a Windows desktop.
5. Publish the installer as a GitHub release asset under the matching tag (for example, `v1.4.6`). Copy `release/public/latest.json` to `release/latest.json` and run `node release/site.mjs` to verify the published bytes. Push the signed manifest and site changes to main. Vercel builds and serves only `release/site` from the repository root.
6. Verify the production download and signature with `.venv/Scripts/python release/verify.py`. The application checks on launch and from Settings. It prompts before downloading an available update, verifies its signed version, byte length and SHA-256, then opens the installer for user confirmation.

</details>

---

<p align="center">
  <sub>Earlier design and progress notes for the hotel prototype are in <a href="docs/history">docs/history</a>. See <a href="SECURITY.md">SECURITY.md</a> for what is stored and what leaves your PC.</sub>
</p>
