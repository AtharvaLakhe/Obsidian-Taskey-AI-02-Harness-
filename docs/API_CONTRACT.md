# Taskey — frontend/backend contract

Backend: `http://127.0.0.1:8000`. Frontend dev: `http://127.0.0.1:5173` (Vite proxies
`/api` and `/ws` to the backend). This contract is owned by the primary agent.

## REST

### `GET /api/health`
```json
{
  "status": "online",
  "runtime": {
    "kind": "dsh",
    "sdk_version": "0.3.1",
    "model": "qwen3.5:4b",
    "provider_label": "DSH runtime · local qwen3.5:4b",
    "genuine_dsh": true,
    "detail": "..."
  },
  "olostep": { "configured": true, "credits_used": 3, "credits_remaining": 4997 },
  "data_mode": "live",
  "providers": [{ "name": "Booking.com", "status": "ready" }]
}
```
`provider_label` MUST be rendered verbatim in the UI. Never render "DeepSeek model".

### `POST /api/task`
Request: `{ "request": "Find me a hotel in London..." }`
Response: `{ "task_id": "abc123", "state": "UNDERSTANDING" }`
Work proceeds asynchronously; follow it on the WebSocket.

### `GET /api/task/{task_id}`
Full snapshot — safe to poll if the socket drops.
Snapshots include a per-task integer `revision`, `optimization` and nullable
`approved_hotel_id`. Ignore older revisions, including replayed state transitions.
`hotels` excludes stays dismissed by the user. Stays excluded by search filters have a null score.
`rejected` contains the hotel ID, name and reason for each exclusion. `near_misses` contains hotel IDs.
Control actions return the updated snapshot on success. An invalid workflow action
returns HTTP 409 without starting a new worker.
```json
{
  "task_id": "abc123",
  "state": "WAITING_FOR_APPROVAL",
  "data_mode": "live",
  "requirements": { "city": "London", "check_in": "2027-03-10", "nights": 5, "guests": 2,
                    "budget_total": 80000, "currency": "INR", "attractions": ["..."] },
  "missing": [],
  "agents": [ { "id": "orchestrator", "name": "Taskey Orchestrator",
                "responsibility": "...", "status": "completed",
                "current_task": "...", "started_at": "...", "completed_at": "...",
                "findings": ["..."], "error": null, "retry_count": 0,
                "allowed_tools": ["..."] } ],
  "checkpoints": [ { "id": "CP01", "label": "Request received", "status": "done",
                     "timestamp": "...", "agent_id": "orchestrator",
                     "next_action": "..." } ],
  "hotels": [ "<Hotel>" ],
  "recommendations": { "best_overall": "<Hotel>", "best_value": "<Hotel>",
                       "best_location": "<Hotel>" },
  "explanation": ["Costs Rs.4,200 more than the cheapest listing, but ..."],
  "stats": { "providers_searched": 2, "properties_discovered": 48,
             "eligible_properties": 12, "elapsed_seconds": 24 },
  "olostep": { "configured": true, "calls": ["<OlostepCall>"], "credits_used": 31,
               "credits_remaining": 4969, "cache_hits": 2, "rows_extracted": 40 },
  "llm": { "llm_calls": 6, "tokens_in": 12043, "tokens_out": 2210 }
}
```

### `Hotel` object
```json
{
  "id": "a1b2c3", "name": "Royal National Hotel", "provider": "Booking.com",
  "source_url": "https://www.booking.com/hotel/gb/royal-national.en-gb.html",
  "retrieved_at": "2026-12-19T08:02:13Z", "data_mode": "live",
  "rating": 3.95, "review_count": 19103, "room_type": "Standard Plus Double Room",
  "image_url": "https://cf.bstatic.com/...", "address": null,
  "lat": 51.52, "lon": -0.12, "amenities": ["1 large double bed"],
  "breakfast_included": null, "free_cancellation": true,
  "cancellation_policy": "Free cancellation",
  "base_price": 108301.0, "currency": "INR",
  "charges": [ { "label": "Taxes and charges", "amount": 0.0,
                 "confidence": "confirmed", "source": "page states ..." } ],
  "booking_total": 108301.0, "transport_estimate": 1681.0,
  "effective_total": 109982.0, "daily_travel_minutes": 11.3,
  "distance_km": { "city_centre": 1.77, "London Eye": 2.1 },
  "score": 0.7421,
  "score_breakdown": { "cost": 0.8, "rating": 0.6, "location": 0.9,
                       "amenities": 0.3, "cancellation": 1.0, "provider": 0.95 },
  "missing_financials": ["price_requires_member_sign_in"],
  "verification": "VERIFIED"
}
```
`charges[].confidence` is one of `confirmed | conditional | estimated | unknown`.
**Render estimates visibly as estimates.** `missing_financials` must be shown, not
hidden — that is the honesty requirement, not a nice-to-have.

### `POST /api/task/{task_id}/clarify`
Request: the filled-in gaps, e.g.
`{ "check_in": "2027-03-10", "check_out": "2027-03-15", "guests": 2, "rooms": 1,
   "breakfast_required": true }`
Response: `{ "task_id": "...", "state": "PLANNING" }`

### `POST /api/task/{task_id}/approve`
Request: `{ "hotel_id": "a1b2c3" }` → snapshot in `PREPARING_CHECKOUT`.
Only a priced, eligible, checked member of the current shortlist can be approved
in `WAITING_FOR_APPROVAL`. The current `VERIFIED` flag covers search-result checks
only. The browser opens the selected listing after approval.

### `POST /api/task/{task_id}/reject`
Send `{ "hotel_id": "a1b2c3" }` to reject a selection. Omitting the body rejects
the current best overall option. The response stays in `WAITING_FOR_APPROVAL`
and includes the reranked alternatives. Rejected hotels stay excluded for this task.

### `POST /api/task/{task_id}/confirm-price` → `{ "state": "CHECKOUT_READY" }`
Only valid in `WAITING_FOR_USER`. Happens when the real provider page shows a price
different from research time — **verified live: research ₹68,623, page ₹69,243.**
`checkout.price_changed` is `true`; `checkout.quoted_price` is the new live figure and
`checkout.recommended_price` the old one. The UI must show BOTH numbers and the
difference, and ask the user to confirm. Present it as a feature ("Taskey caught a
price change before you booked"), not an error.

If instead `checkout.needs_manual_takeover` is `true`, the listing, trip parameters,
visible commitment control or single labelled stay total could not be established.
Show an "Open provider page" button (link to `checkout.final_url` or `source_url`)
and do NOT offer confirm-price — the endpoint returns 409 in that case.

### `task.checkout` object (populated after approval)
```json
{ "hotel_name": "The Haydon by Nestor", "provider": "Booking.com",
  "source_url": "...", "final_url": "...?checkin=2027-03-10&...",
  "recommended_price": 68623.0, "quoted_price": 69243.0, "price_changed": true,
  "currency": "INR", "boundary_reached": true, "needs_manual_takeover": false,
  "stopped_reason": "page contains commitment controls",
  "payment_submitted": false, "reservation_created": false,
  "screenshots": ["<id>-listing.png", "<id>-boundary.png"],
  "steps": [ { "action": "navigate:listing", "decision": "ALLOW",
               "reason": "transition permitted", "stage": "listing" },
             { "action": "scan:listing", "decision": "STOP_BOUNDARY",
               "reason": "page contains commitment controls", "stage": "listing" } ],
  "guard": { "stage": "listing", "boundary_reached": true, "trail": ["..."] },
  "traveller": { "firstName": "Alex", "lastName": "Demo",
                 "email": "alex.demo@example.invalid" } }
```
`steps` is the guard's audit trail — worth rendering on the checkout screen as proof
the AI was stopped by deterministic code, not by its own judgement.
Screenshots are served at `GET /api/shots/{filename}`.

### `POST /api/task/{task_id}/preference`
Request: `{ "optimization": "best_location" }`
One of `balanced | cheapest | highest_rated | best_location | most_flexible`.
Response: reranked snapshot. Only valid in `WAITING_FOR_APPROVAL`.

### `POST /api/task/{task_id}/pause` · `/resume` · `/stop`
`pause` is allowed during research, analysis and verification. An active read may
finish. Subsequent work waits until `resume` restores that same stage. Checkout
supports emergency stop only. `stop` cancels active work, engages the active
browser guard and returns `CANCELLED`. Repeating it is safe. A stopped task
cannot resume. `CHECKOUT_READY` and `FAILED` are terminal.

### `GET /api/task/{task_id}/summary.html`
The downloadable booking **preparation** summary is available only in `CHECKOUT_READY`.

### `POST /api/data-mode`
`{ "mode": "live" | "recorded" }` — the presenter explicitly opts into recorded data.
Never switch automatically.

## WebSocket `GET /ws/{task_id}`

Server pushes `AppEvent` frames:
```json
{ "task_id": "abc123", "agent_id": "research", "agent_name": "Research Agent",
  "event_type": "provider_search_started", "status": "running",
  "message": "Searching Booking.com for London hotels", "provider": "Booking.com",
  "timestamp": "2026-12-19T08:02:13Z", "data": {} }
```

Event types: `task_created`, `intent_extracted`, `clarification_required`,
`agent_started`, `agent_completed`, `agent_failed`, `browser_opened`,
`provider_search_started`, `provider_search_completed`, `listing_discovered`,
`price_extracted`, `fee_detected`, `route_calculated`, `ranking_completed`,
`verification_completed`, `approval_requested`, `approval_received`,
`checkout_preparation_started`, `commitment_boundary_detected`, `checkout_ready`,
`task_paused`, `task_cancelled`, plus two of ours:
- **`olostep_call`** — `data` is an `OlostepCall`. Drives the Data Layer panel.
- **`state_changed`** — `data: { "from": "RESEARCHING", "to": "ANALYZING", "revision": 5 }`
- **`task_resumed`** and **`approval_rejected`** record user controls.

### `OlostepCall` object
```json
{ "call_id": "7cf28bad", "endpoint": "/v1/scrapes", "method": "POST",
  "target_url": "https://www.booking.com/searchresults...", "mode": "markdown",
  "parser_id": null, "credits": 1, "latency_ms": 4291, "http_status": 200,
  "cached": false, "ok": true, "error": null, "rows_extracted": 20,
  "started_at": "2026-12-19T08:02:13Z" }
```
`mode` is `llm_extract | parser | markdown | html`.

On connect the server replays the task's event history, so a late-connecting client
still renders the full timeline.

## Agent roster (fixed ids, fixed order)
| id | name |
|---|---|
| `orchestrator` | Taskey Orchestrator |
| `research` | Research Agent |
| `financial` | Financial Intelligence |
| `geographic` | Geographic Intelligence |
| `decision` | Decision Agent |
| `verification` | Verification Agent |

Statuses: `pending | running | waiting | completed | failed` →
gray / blue / orange / green / red.

## Checkpoints (8, collapsed from the spec's 20)
`CP01` Request received · `CP02` Requirements extracted · `CP03` Plan generated ·
`CP04` Real results collected · `CP05` Analysis completed · `CP06` Candidates
verified · `CP07` Approval received · `CP08` Checkout ready.

## Workflow states
`IDLE`, `UNDERSTANDING`, `NEEDS_INFORMATION`, `PLANNING`, `RESEARCHING`, `ANALYZING`,
`VERIFYING`, `WAITING_FOR_APPROVAL`, `PREPARING_CHECKOUT`, `WAITING_FOR_USER`,
`CHECKOUT_READY`, `PAUSED`, `FAILED`, `CANCELLED`.
