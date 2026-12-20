# Taskey — locked decisions

Verified 2026-12-19 before build. These are settled; do not re-litigate.

## Runtime
- **Agent runtime:** DeepSeek Harness (DSH), Python SDK `deepseek-harness` 0.3.1.
  **VERIFIED BY INTROSPECTION, not by docs.** The published web docs describe the
  TypeScript runtime (sessions, dsh_home, profiles, subagent providers, stdio
  JSON-RPC). The Python package is a DIFFERENT, smaller thing:
  - `DeepSeekHarness(api_key=None, base_url=None, *, salvage_tool_calls=True,
    normalize_cache_fields=True, warn_on_missing_reasoning=True,
    disable_thinking_by_default=False, raw_dump_path=None)`
  - Methods: **`chat`** and **`stream_chat`** only. A thin wrapper around
    `openai.OpenAI` adding DeepSeek V4 safety guards (tool-call leakage salvage,
    reasoning-content checks, cache-field normalisation, strict-mode corruption
    detection).
  - `chat()` returns a normalised **dict**, not an OpenAI object:
    `{message: {role, content, tool_calls}, usage: {...}, finish_reason, salvage, raw}`
    `usage` carries `prompt_cache_hit_tokens`, `cache_hit_rate`, `estimated_cost_usd`.
  - **No sessions, no subagents, no MCP, no plugin registration in the Python SDK.**
    Multi-agent orchestration is built in our app layer on top of DSH `chat` calls.
    Spec section 5's AgentRuntime maps onto that; we must NOT claim DSH-native
    subagents, because this package does not provide them.
  - `KNOWN_MODELS` = deepseek-flash, deepseek-v4-pro, deepseek-v4-flash,
    deepseek-reasoner, deepseek-v4-flash-vision-exp.
  - **Because it accepts `base_url`, DSH points directly at local Ollama.** A
    documented parameter, not a hack.
  - SMOKE TEST PASSED (spec section 5): `DeepSeekHarness(api_key="ollama",
    base_url="http://127.0.0.1:11434/v1").chat(model="qwen3.5:4b", tools=[...])`
    returned correct tool-call args for all 7 fields in 5.4s.
- **Model: fully offline.** Local Ollama 0.40.24 at `http://127.0.0.1:11434/v1`
  (OpenAI-compatible), model `qwen3.5:4b` (Q4_K_M, 262k ctx, tools+thinking+vision).
  DSH reaches it by passing `base_url` straight to the Ollama OpenAI-compatible endpoint.
  - Tool-calling PROVEN: returned `{"city":"London","guests":2,"nights":5,"max_budget_inr":80000}`
    in 10.9s cold on an RTX 5050 8GB.
  - **Honesty rule:** UI must read "DSH runtime · local Qwen3.5-4B". The harness is
    genuinely DSH; the model is NOT a DeepSeek model. Never imply otherwise.
  - DeepSeek-R1 distills <671b do NOT reliably tool-call on Ollama. Rejected.
- **No cloud LLM key is used.** `deepseek-chat`/`deepseek-reasoner` are deprecated
  2026-07-24; current cloud IDs would be `deepseek-v4-flash`/`deepseek-v4-prod`.

## Data layer — Olostep (sponsor integration, must be visible)
- `POST https://api.olostep.com/v1/scrapes`, `Authorization: Bearer $OLOSTEP_API_KEY`.
- **Budget: 5,000 credits** (sponsor-provided, confirmed 2026-12-19). The earlier
  500-credit free-tier constraint no longer applies: use llm_extract, /v1/answers and
  per-hotel detail scrapes freely.
- Credit costs: scrape 1 · parser 1-5 · **llm_extract 10** · **answers 20** ·
  crawl/batch 1 per page · map 1 + 1 per 1000 URLs. Cache stays on - free re-runs
  during development, and cache hits are labelled honestly in the tray.
- No hotel/booking parser exists. Use `llm_extract` + JSON schema on listing pages.
  `@olostep/google-maps` (name/address/rating/reviews) feeds the Location agent cheaply.
- Params: `formats`, `parser`, `llm_extract`, `wait_before_scraping`, `country`,
  `screenshot`, `remove_css_selectors`, `actions`.
- **Why Olostep over raw Playwright for research:** JS rendering + residential IPs get
  genuine Booking.com/Agoda data via a licensed provider, instead of us defeating
  anti-bot protections — which spec section 8 forbids.
- **Requirement from stakeholders:** Olostep usage must be visibly surfaced in the
  Agent Tray — per-call endpoint, mode, credits, running balance, latency, status,
  cache hit/miss, rows extracted. Implemented as `OlostepCall` telemetry.

## Division of labour
- **Olostep** = Research agent's data source (real listings, reliable).
- **Playwright** (1.66.1, Chromium present, visible window) = Verification agent +
  checkout navigation on the real listing URL Olostep returned. Judges watch a real
  browser drive a real site.
- **Deterministic Python** = ALL money math, dedup, normalisation, ranking, and the
  payment-boundary guard. A 4B model must never compute totals.
- **Local LLM** = intent extraction, clarification generation, recommendation prose.

## Scope cuts from the 300-min spec
- 20 checkpoints -> 8 the UI can actually render. The 14-state enum and the checkpoint
  ledger were one state machine described twice.
- Agent status derived from DSH `session.event` stream, not hand-maintained.
- P1 cut order if clock runs short: voice input, React Flow graph, embedded browser
  preview, desktop packaging.

## Hard rules (non-negotiable)
- Never fabricate prices, ratings, availability, confirmations, PNRs or receipts.
- Recorded-data mode must be visibly labelled; never silently substituted for live.
- Stop before ANY payment or binding reservation. Guard is deterministic code with
  per-provider allowed transitions — never the model's judgement. Terminal state is
  `CHECKOUT_READY`.
- Test the guard with local fixture pages only. Never against a real purchase flow.
- Unknown charges are flagged as unknown, never assumed zero.
