# Graph Report - Obsidian-Taskey-AI-02-Harness-  (2026-12-19)

## Corpus Check
- 72 files · ~92,974 words
- Verdict: corpus is large enough that graph structure adds value.

## Summary
- 602 nodes · 1256 edges · 32 communities (26 shown, 6 thin omitted)
- Extraction: 89% EXTRACTED · 11% INFERRED · 0% AMBIGUOUS · INFERRED: 141 edges (avg confidence: 0.63)
- Token cost: 129,788 input · 0 output

## Community Hubs (Navigation)
- Frontend UI Screens
- Workflow Orchestrator and Booking Parser
- Frontend Dependencies
- Frontend API and State
- Checkout Commitment Guard
- FastAPI HTTP Surface
- Stack and Agent Concepts
- Olostep Data Layer
- DSH Agent Runtime
- TS App Compiler Config
- Finance and Ranking Engine
- TS Node Compiler Config
- Playwright Checkout Executor
- Checkpoints and Event Contract
- Event Bus
- Geocoding Service
- WebSocket Client
- Listing Diagnostic Probe
- TS Project References
- Live vs Recorded Data Mode
- HTTPX Dependency
- Dotenv Dependency
- Health Endpoint

## God Nodes (most connected - your core abstractions)
1. `cx()` - 49 edges
2. `useAtlas` - 38 edges
3. `CheckoutGuard` - 27 edges
4. `Task` - 27 edges
5. `Orchestrator` - 26 edges
6. `compilerOptions` - 18 edges
7. `Decision` - 17 edges
8. `OlostepClient` - 17 edges
9. `money()` - 17 edges
10. `AtlasState` - 16 edges

## Surprising Connections (you probably didn't know these)
- `main()` --uses--> `OlostepClient`  [INFERRED]
  scripts/probe_booking.py → backend/services/olostep.py
- `main()` --uses--> `OlostepClient`  [INFERRED]
  scripts/probe_olostep.py → backend/services/olostep.py
- `fastapi>=0.115` --references--> `Section 3 — Stack`  [INFERRED]
  backend/requirements.txt → docs/SPEC.md
- `uvicorn[standard]>=0.32` --references--> `Section 3 — Stack`  [INFERRED]
  backend/requirements.txt → docs/SPEC.md
- `pydantic>=2.9` --references--> `Section 3 — Stack`  [INFERRED]
  backend/requirements.txt → docs/SPEC.md

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **Division of labour across data/browser/compute/LLM layers** — docs_decisions_olostep, docs_decisions_playwright_role, docs_decisions_deterministic_python, docs_decisions_ollama_qwen [EXTRACTED 0.90]
- **Fixed agent roster (ids and order)** — docs_api_contract_agent_orchestrator, docs_api_contract_agent_research, docs_api_contract_agent_financial, docs_api_contract_agent_geographic, docs_api_contract_agent_decision, docs_api_contract_agent_verification [EXTRACTED 0.90]
- **Tested hotel providers (Booking.com, Hotels.com, Agoda)** — progress_bookingcom, progress_hotelscom, progress_agoda [EXTRACTED 0.85]

## Communities (32 total, 6 thin omitted)

### Community 0 - "Frontend UI Screens"
Cohesion: 0.06
Nodes (86): EASE, StartupAnimation(), App(), AgentGraph(), AtlasNode(), NodeData, nodeTypes, AGENT_ICON (+78 more)

### Community 1 - "Workflow Orchestrator and Booking Parser"
Cohesion: 0.06
Nodes (45): debug_stats(), _first(), listing_url(), _num(), parse_search_markdown(), Any, Hotel, Requirements (+37 more)

### Community 2 - "Frontend Dependencies"
Cohesion: 0.04
Nodes (47): dependencies, leaflet, lucide-react, motion, react, react-dom, react-leaflet, reactflow (+39 more)

### Community 3 - "Frontend API and State"
Cohesion: 0.09
Nodes (35): ApiError, socket, AtlasState, Connection, initial, Screen, screenForState(), seedAgents() (+27 more)

### Community 4 - "Checkout Commitment Guard"
Cohesion: 0.13
Nodes (30): CheckoutGuard, CheckoutStage, Decision, GuardVerdict, Enum, str, Deterministic commitment boundary - spec sections 9 and 10. This module is the…, One guard instance per checkout attempt. (+22 more)

### Community 5 - "FastAPI HTTP Surface"
Cohesion: 0.10
Nodes (38): approve(), ApproveRequest, clarify(), confirm_price(), create_task(), data_mode(), DataModeRequest, get_task() (+30 more)

### Community 6 - "Stack and Agent Concepts"
Cohesion: 0.05
Nodes (40): deepseek-harness>=0.3.1, fastapi>=0.115, playwright>=1.49, pydantic>=2.9, uvicorn[standard]>=0.32, websockets>=13.0, decision — Decision Agent, financial — Financial Intelligence (+32 more)

### Community 7 - "Olostep Data Layer"
Cohesion: 0.10
Nodes (19): JSON Schema handed to Olostep llm_extract. Top level must be an object., _count_rows(), MissingKeyError, OlostepClient, OlostepError, Any, Olostep web-data client. Olostep is the real data layer: it fetches booking…, Snapshot for the tray's Data Layer panel. (+11 more)

### Community 8 - "DSH Agent Runtime"
Cohesion: 0.12
Nodes (10): AgentRuntime, Any, AgentRuntime - spec section 5, mapped onto what DSH 0.3.1 actually provides.…, One DSH turn. Returns {content, tool_calls, usage, finish_reason}. Raises…, Force one tool call and return its arguments - our structured-output path., Application-level runtime. Operations named per spec section 5., RuntimeInfo, Session (+2 more)

### Community 9 - "TS App Compiler Config"
Cohesion: 0.08
Nodes (23): compilerOptions, allowArbitraryExtensions, allowImportingTsExtensions, erasableSyntaxOnly, jsx, lib, module, moduleDetection (+15 more)

### Community 10 - "Finance and Ranking Engine"
Cohesion: 0.15
Nodes (20): apply_hard_constraints(), attach_attraction_distances(), compute_finances(), explain(), haversine_km(), _normalize(), optimize_route(), pick_three() (+12 more)

### Community 11 - "TS Node Compiler Config"
Cohesion: 0.10
Nodes (19): compilerOptions, allowImportingTsExtensions, erasableSyntaxOnly, lib, module, moduleDetection, noEmit, noFallthroughCasesInSwitch (+11 more)

### Community 12 - "Playwright Checkout Executor"
Cohesion: 0.18
Nodes (9): CheckoutPreparer, Any, Hotel, Requirements, Visible-Chromium checkout preparation. Every navigation, click and fill is…, Read the prices currently shown and compare with what we recommended. A listing…, Navigate and let the page settle the way any visitor's browser would. Providers…, Open the real listing, walk permitted steps, stop at the boundary. (+1 more)

### Community 13 - "Checkpoints and Event Contract"
Cohesion: 0.14
Nodes (18): Checkpoints CP01–CP08, OlostepCall object, WebSocket AppEvent — /ws/{task_id}, Workflow states enum, Olostep data layer decisions, Scope cuts from the 300-min spec, Section 10 — Checkpoints (CP01–CP20), Section 21 — Event system (+10 more)

### Community 14 - "Event Bus"
Cohesion: 0.33
Nodes (4): AppEvent, EventBus, Any, Queue

### Community 15 - "Geocoding Service"
Cohesion: 0.36
Nodes (7): geocode(), geocode_many(), _load(), Geocoding via OpenStreetMap Nominatim. Free, no key, requires a real User-…, Return (lat, lon) or None. None means 'unknown', never a guessed coordinate., Sequential by design - Nominatim's usage policy asks for 1 req/sec., _save()

### Community 17 - "Listing Diagnostic Probe"
Cohesion: 0.67
Nodes (3): main(), probe(), What does Chromium actually get from a Booking.com listing? Diagnostic only.

## Knowledge Gaps
- **112 isolated node(s):** `name`, `private`, `version`, `type`, `dev` (+107 more)
  These have ≤1 connection - possible missing edges or undocumented components.
- **6 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `CheckoutPreparer` connect `Playwright Checkout Executor` to `Workflow Orchestrator and Booking Parser`, `Checkout Commitment Guard`, `FastAPI HTTP Surface`?**
  _High betweenness centrality (0.057) - this node is a cross-community bridge._
- **Why does `Task` connect `Workflow Orchestrator and Booking Parser` to `Olostep Data Layer`?**
  _High betweenness centrality (0.032) - this node is a cross-community bridge._
- **Why does `CheckoutGuard` connect `Checkout Commitment Guard` to `Playwright Checkout Executor`?**
  _High betweenness centrality (0.030) - this node is a cross-community bridge._
- **Are the 15 inferred relationships involving `CheckoutGuard` (e.g. with `CheckoutPreparer` and `.__init__()`) actually correct?**
  _`CheckoutGuard` has 15 INFERRED edges - model-reasoned connections that need verification._
- **Are the 7 inferred relationships involving `Task` (e.g. with `AgentState` and `Checkpoint`) actually correct?**
  _`Task` has 7 INFERRED edges - model-reasoned connections that need verification._
- **Are the 6 inferred relationships involving `Orchestrator` (e.g. with `AgentStatus` and `Requirements`) actually correct?**
  _`Orchestrator` has 6 INFERRED edges - model-reasoned connections that need verification._
- **What connects `name`, `private`, `version` to the rest of the system?**
  _112 weakly-connected nodes found - possible documentation gaps or missing edges._