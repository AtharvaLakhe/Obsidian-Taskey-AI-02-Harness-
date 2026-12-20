# Taskey architecture

This file shows where every agent and key component lives, so you can answer "where is X?" in one hop. Symbols are named (`file` → `function`) rather than line numbers, so the map stays correct as code moves. Search for the symbol to jump to it.

## System at a glance

```mermaid
flowchart LR
    UI["React UI<br/>frontend/src"] -->|"REST /api + session token"| API["FastAPI<br/>backend/main.py"]
    API -->|"events over /ws"| UI
    API --> H["Desktop harness<br/>backend/harness/desktop.py"]
    API --> T["Travel skill<br/>backend/workflows"]
    H --> FF["freefall agent<br/>(desktop input)"]
    H --> BA["Browser agent<br/>(Chrome over CDP)"]
    H --> EA["Email agent<br/>(Gmail compose)"]
    H --> MEM["Agentic loop +<br/>episodic memory"]
    FF & BA & EA --> G["Gemini"]
    T --> ORC["Orchestrator + 5 agents"]
    T --> TRIP["Trip planner + leg / stay / budget agents"]
    ORC & TRIP --> OL["Olostep data layer"]
    ORC & TRIP --> LLM["DSH runtime<br/>local Qwen via Ollama"]
    API --> CO["Checkout agent<br/>+ checkout guard"]
```

There are two products in one app:
- **Desktop harness.** You state a goal and Taskey uses the desktop, browser or Gmail to reach it. Gemini does the planning.
- **Travel skill.** Hotels, flights, trains and multi-city trips. A local model handles language, and deterministic Python computes every number.

## How the agents form the agentic AI loop

Every goal runs through one loop. Each box names the agent or component that does that stage. The loop repeats until the result check says the goal is achieved.

```mermaid
flowchart TD
    U(["You: a goal in plain language"]) --> R

    subgraph LOOP["Agentic AI loop: harness/agentic.py"]
        R["1. Goal understanding<br/>Goal router<br/>desktop.py: start, split_goal"]
        M["2. Memory retrieval<br/>Episodic memory: agentic.recall<br/>+ working memory: GoalRun tasks and steps"]
        P["3. Planning<br/>Gemini planner"]
        S{"Safety gate<br/>risky action?"}
        A["4. Execute actions"]
        O["5. Environment monitoring<br/>screenshots and page snapshots"]
        E{"6. Result evaluation<br/>Goal achieved?"}
        F["7. Self-reflection<br/>fresh look, different approach<br/>or ask you what happened"]
        W["8. Memory update<br/>agentic.remember<br/>success or failure reason saved"]
    end

    subgraph AGENTS["Action agents"]
        D["Desktop agent<br/>freefall: mouse and keyboard"]
        B["Browser agent<br/>browser-harness: Chrome"]
        EM["Email agent<br/>Gmail compose + Send"]
    end

    R --> M --> P --> S
    S -->|"safe, or Full permission"| A
    S -->|"needs approval"| YOU["You approve or deny"]
    YOU -->|"approve"| A
    A --> D & B & EM
    D & B & EM --> O
    O --> E
    E -->|"No: next turn"| P
    E -->|"Stuck"| F
    F -->|"learn and adapt"| P
    E -->|"Yes"| W
    W --> DONE(["Goal achieved"])
    W -.->|"lessons for the next similar goal"| M

    LOOP -.->|"every stage streams events"| UI["Event bus to WebSocket<br/>Agent tray + live loop panel"]
```

The travel skill uses the same pattern with a team of agents. One orchestrator delegates, and each agent owns one job:

```mermaid
flowchart LR
    Q(["Travel request"]) --> ASK["Ask router<br/>services/ask.py"]
    ASK --> ORC["Taskey Orchestrator<br/>understands, asks for missing details"]
    ASK --> TP["Trip planner<br/>reads places from a document"]

    ORC --> RES["Research agent<br/>Olostep listings"]
    RES --> GEO["Geographic agent<br/>distances, route"]
    RES --> FIN["Financial agent<br/>true cost"]
    GEO & FIN --> DEC["Decision agent<br/>filter and rank"]
    DEC --> VER["Verification agent<br/>independent check"]
    VER --> CO["Checkout agent + guard<br/>stops at the payment page"]

    TP --> LEG["Leg agents<br/>one per journey, in parallel"]
    TP --> STAY["Stay agents<br/>one per city, in parallel"]
    LEG & STAY --> BUD["Budget agent<br/>adds it up"]
```

## Agents

### Desktop harness: `backend/harness/`

| Agent | Where | What it does |
|---|---|---|
| **Goal router** | `harness/desktop.py` → `start()`, `split_goal()` | Picks the engine (email, browser or desktop) and splits "A then B" into ordered tasks. |
| **Desktop agent (freefall)** | `harness/desktop.py` → `_launch()`, `_reader()`, `_handle_line()`, `config_text()` | Runs the freefall driver as a separate process and parses its output into steps, confirmations and results. Retries a stuck task once. Gemini is the planner, the decider and the click grounder. |
| **Browser agent** | `harness/browser_agent.py` → `run_goal()`, `gemini()`, `TOOLS`, `RISKY` | Gemini function-calling loop over the user's Chrome, through browser-harness (CDP). Refuses password and OTP fields. Hands captchas to the user. Risky clicks need approval. |
| **Email agent** | `harness/email_skill.py` → `plan()`, `validate()`, `compose_url()`. Run flow: `harness/desktop.py` → `_email_flow()`, `_schedule_followups()`, `_send_again()` | Gemini writes the email, and recipients must appear verbatim in the goal. Gmail opens prefilled, freefall only presses Send, and "send again in N min" is scheduled. |
| **Agentic loop + episodic memory** | `harness/agentic.py` → `STAGES`, `recall()`, `lessons()`, `remember()`. Hooks: `harness/desktop.py` → `_begin()`, `_stage()`, `_close_loop()` | Goal understanding → memory retrieval → planning → actions → monitoring → result evaluation → self-reflection → memory update. Each stage moves only on a real run event. Past goals are saved per Windows account and fed back to the planner as notes. |

### Travel skill: `backend/workflows/`, `backend/services/`

| Agent | Where | What it does |
|---|---|---|
| **Ask router** | `services/ask.py` → `classify()`, `decide()`, `ask()` | Routes a request to hotel, flight, train or trip, and parses dates, budget and travellers in code. |
| **Taskey Orchestrator** | `workflows/orchestrator.py` → `Orchestrator.run_understanding()`, `run_pipeline()`. The roster is `AGENT_ROSTER`. | Extracts intent, asks for missing details, then delegates to the five agents below. |
| **Research agent** | `workflows/orchestrator.py` → `Orchestrator._research()`; `services/olostep.py`, `providers/booking.py`, `providers/google_hotels.py` | Finds real listings through Olostep. |
| **Geographic intelligence** | `Orchestrator._analyze()`; `services/intelligence.py` → `haversine_km()`, `optimize_route()`; `services/geocode.py` | Distances, airport radius and visiting order. |
| **Financial intelligence** | `Orchestrator._analyze()`; `services/intelligence.py` → `compute_finances()` | True stay cost, including fees and transport. |
| **Decision agent** | `Orchestrator._analyze()`; `services/intelligence.py` → `apply_hard_constraints()`, `rank()` | Filters and ranks eligible stays. |
| **Verification agent** | `Orchestrator._verify()`, `_check_shortlist()` | Checks the shortlist against search results independently. |
| **Trip planner** | `workflows/trip.py` → `TripPlanner.extract()`, `run()` | Reads places from a document and checks each one appears in it. Dates are computed in code. |
| **Leg agents / stay agents** | `workflows/trip.py` → `TripPlanner.leg_agent()`, `stay_agent()` | One agent per transport leg (ixigo fares) and one per city stay. They run in parallel. |
| **Budget agent** | `workflows/trip.py` → `TripPlanner.run()` (agent id `budget`) | Adds up the chosen options. |
| **Checkout agent** | `automation/checkout.py` → `start_hotel()`; `automation/browser.py` → `CheckoutPreparer`, `HandoffPreparer` | Fills the Booking.com form from the traveller profile and **stops at the payment page**. Never pays and never books. |
| **Checkout guard** | `automation/checkout_guard.py` → `CheckoutGuard` | Allowlist of the only buttons and fields the automation may touch. Anything else hands the window to the user. |

## Key components

| Component | Where | Notes |
|---|---|---|
| API entry point | `backend/main.py` → `app`, `protect_local_app()`, `valid_token()`, `websocket_endpoint()` | Loopback only, with Host, Origin and Sec-Fetch-Site checks and a per-launch `SESSION_TOKEN`. |
| Desktop launcher | `backend/desktop.py` → `run()`, `launch()`, `index()`, `self_test()` | Starts uvicorn on port 48732, opens Edge in app mode and injects the session token into the page. |
| Event bus | `services/events.py` → `EventBus` → `/ws/{id}` → `frontend/src/services/socket.ts` → `components/AgentTray.tsx` | Every agent event the UI shows travels this path. |
| LLM runtime (travel) | `harness/runtime.py` → `AgentRuntime`, `runtime` | DeepSeek Harness (DSH) over a local Ollama model (`LOCAL_MODEL`, default `qwen3.5:4b`). |
| Secrets | `services/credentials.py` → `get()`, `save()`, `migrate_env()`, `child_env()` | API keys are encrypted with Windows DPAPI per user. Old `.env` keys are migrated in. |
| Traveller profile | `services/profile.py` | DPAPI-encrypted and has no payment fields. |
| Signed updates | `services/updates.py` → `verify()`, `install()`; `release/sign.py`; `backend/services/update.pub` | Ed25519-signed manifest, with size and SHA-256 checked before setup runs. |
| Request limits | `services/local_session.py` → `RequestSizeLimit` | Caps request body size. |
| Data paths | `backend/paths.py` | `%LOCALAPPDATA%\Taskey` when installed; the repo root from source. |

## Frontend: `frontend/src/`

| Piece | Where |
|---|---|
| Goal input (home) | `screens/HarnessHome.tsx` |
| Live run view and **Agentic AI loop** panel | `screens/GoalScreen.tsx` → `GoalScreen`, `AgentLoop` |
| Agent tray (live agent activity) | `components/AgentTray.tsx` |
| Travel screens | `screens/HomeScreen.tsx`, `TripScreen.tsx`, `ComparisonScreen.tsx`, `CheckoutScreen.tsx` |
| API client / event socket | `services/api.ts`, `services/socket.ts` |
| State | `stores/useRuns.ts` (runs and goals), `stores/useTaskey.ts` (app) |
| Types | `types/contract.ts` (mirrors `docs/API_CONTRACT.md`) |

## Release and CI

| Piece | Where |
|---|---|
| Windows build (PyInstaller + Inno Setup) | `release/build.ps1`, `release/taskey.iss` |
| Release signing / verification | `release/sign.py`, `release/verify.py` |
| Download site (Vercel) | `download/`, `release/site.mjs`, `vercel.json` |
| CI (Windows: tests, lint, build) | `.github/workflows/checks.yml` |

## Tests: `tests/`

| Area | Test file |
|---|---|
| Desktop harness, recovery, confirmations | `test_desktop.py` (uses `fake_freefall.py`, so the real desktop is never touched) |
| Agentic loop and memory | `test_agentic.py` |
| Browser agent | `test_browser_agent.py` |
| Email agent and scheduled resends | `test_email_skill.py` |
| Security (token, origin, limits) | `test_security.py` |
| Travel pipeline and agents | `test_workflow.py`, `test_trip.py`, `test_ask.py`, `test_travel.py`, `test_hotel_selection.py`, `test_google_hotels.py`, `test_geocode.py`, `test_options.py` |
| Checkout guard | `test_checkout_guard.py` |
| Updates and desktop lifecycle | `test_updates.py`, `test_desktop_lifecycle.py` |

Run everything with `.venv/Scripts/python -m unittest discover -s tests`.

## Quick answers

- **Which model drives the desktop?** Gemini (`gemini-3.5-flash-lite`). See `harness/desktop.py` → `planner()` and `config_text()`.
- **Where is the multi-agent part?** The travel pipeline: `workflows/orchestrator.py` (orchestrator plus five agents) and `workflows/trip.py` (leg, stay and budget agents running in parallel). On the harness side, Taskey routes each goal to the desktop, browser or email agent.
- **Where is the "agentic AI" loop?** `harness/agentic.py`. It is shown live in `frontend/src/screens/GoalScreen.tsx` → `AgentLoop`.
- **Where does memory live?** `%LOCALAPPDATA%\Taskey\.cache\agent-memory.jsonl`, DPAPI-protected and capped at 200 episodes. See `harness/agentic.py` → `remember()`.
- **What stops it paying or booking?** `automation/checkout_guard.py` (button and field allowlist) and the payment-page stop in `automation/browser.py`.
- **How do agents report progress?** `services/events.py` → `EventBus.emit()` → WebSocket → `components/AgentTray.tsx`.
- **What leaves the PC?** See `SECURITY.md`.
