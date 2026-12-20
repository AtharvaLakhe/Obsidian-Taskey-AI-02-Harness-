# Taskey — progress

Started 2026-12-19. Original budget 300 minutes. Remaining time is untracked.

## Phase 1 — workflow control and safety

- Each task owns its background worker and checkout guard. Emergency stop freezes
  the guard, cancels work and waits for browser cleanup. Repeating Stop is safe.
  A stopped task cannot restart or emit a late checkout success.
- Pause holds research, analysis and verification at safe points. An in-flight
  read may finish. Resume continues the same stage. During checkout, use Stop.
- Approval requires a priced, checked, eligible option from the current shortlist.
  Rejection removes the selected property and recomputes the remaining options
  using the current optimization. Invalid actions return HTTP 409.
- Checkout requires the original dated listing, a visible commitment control and
  one labelled INR stay total. Ambiguity requires manual review. A different
  total needs explicit confirmation. Only CHECKOUT_READY permits summary download.
- The UI uses server snapshots and revision numbers to handle stale responses.
  It reports failed control requests and offers a new search after cancellation.

## Local test procedure

2026-12-19 — 68 guard assertions and 22 workflow tests passed. Six workflow
tests exercised Chromium checkout fixtures and three exercised the built React
UI against FastAPI with the event stream disconnected. The production frontend
build and lint passed. Vite warned about the main bundle exceeding 500 kB.
No live listings, real purchases, Ollama requests or Olostep calls were used.

Use the backend requirements, Playwright Chromium and the locked frontend dependencies.
Build the frontend first so the UI tests run. The tests use synthetic fixtures and
intercept browser requests locally. They require neither Olostep credits nor Qwen.

```powershell
npm run build --prefix frontend
npm run lint --prefix frontend
.\.venv\Scripts\python.exe tests/test_checkout_guard.py
.\.venv\Scripts\python.exe tests/test_workflow.py
```

## Current scope and next work

The repository contains a FastAPI backend, WebSocket event bus, six application-level
agent roles, DSH adapter, Booking.com parser, scoring and geography services, React UI,
Playwright listing review and HTML preparation summary.

1. **Phase 2** — implement Hotels.com parsing, concurrent provider searches, partial
   failure handling, deduplication and accurate provider readiness.
2. **Phase 3** — verify shortlist entries independently and improve charge handling.
3. **Phase 4** — obtain genuine hotel coordinates and match quotes to exact rooms
   and rate conditions before extending permitted checkout navigation.
4. **Phase 5** — connect recorded mode, run the demo checklist and deliver the
   Windows launcher, README and demo script.

## Historical integration evidence

These observations predate Phase 1. They do not establish current machine setup.

| Thing | Evidence |
|---|---|
| **Olostep auth + API** | `POST /v1/scrapes` → HTTP 200, 4.3s, markdown returned. 1 credit. |
| **Olostep → Booking.com** | 122,420 chars of real London search results, 68 `Rs.` prices. |
| **Olostep → Hotels.com** | 6,244 chars, 21 real prices. Second independent provider. |
| **Booking.com parser** | 20/20 listings with price, rating, reviews, room type, distance, image, tax status. Real hotels: AMTD Dao by Dorsett ₹83,977 · Millennium Gloucester ₹83,852 · Royal National ₹108,301. |
| **Local LLM tool-calling** | `qwen3.5:4b` via Ollama returned correct `search_hotels` args in 10.9s cold. |
| **Playwright** | The earlier environment reported 1.66.1 and Chromium. |

## Credits
The sponsor allowance is 5,000 per docs/history/DECISIONS.md. Current account balance
was not checked. The local usage counter tracks app calls. Live scrapes write to
`.cache/olostep/`. Task creation still defaults to live mode.

## Architecture decisions that changed during build
- **llm_extract abandoned for search pages.** Olostep returned `504 upstream_timeout`
  on Booking.com's 120KB search page. Replaced with: Olostep fetches markdown
  (1 credit) and Python parses the result. `llm_extract` stays available for irregular pages.
- **Agoda dropped.** `504 upstream_timeout`, twice. Booking.com + Hotels.com are the
  two independent providers required by spec section 7.
- **Locale matters.** `country="IN"` returns Hindi (`.hi.html`) pages. Use
  `searchresults.en-gb.html` + `lang=en-gb` + `country="GB"` +
  `selected_currency=INR`, which yields English pages with `Rs.` prices.

## Blockers
- The live request flow requires Ollama serving `qwen3.5:4b` and an Olostep key.
  The current Phase 1 tests isolate both services. A synchronous model request
  already running in a thread may finish after Stop. Its result is discarded.
- The earlier Olostep Agents API access restriction remains unverified. The app
  coordinates specialist roles itself using the DSH Python SDK for model calls.

## Previously tested providers
- **Booking.com** — WORKING via Olostep. Real structured data, 20/20 field coverage.
- **Hotels.com** — WORKING via Olostep. Parser not yet written.
- **Agoda** — FAILS (504 upstream_timeout). Not used.

## Known limitations
- The search-stage VERIFIED flag records internal checks. Independent provider
  verification is pending. The browser currently stops on the listing page.
- Location estimates derived from distance alone cannot establish a hotel's
  direction from the city centre. Map positions and derived costs need correction.
- Booking.com shows "Sign in for this members-only price" on ~10/20 listings. Flagged
  as `price_requires_member_sign_in` rather than treated as a confirmed price.
- Ratings normalised from Booking's /10 to /5 for cross-provider comparison.
- Distance from centre is Booking's own figure, converted miles→km.
