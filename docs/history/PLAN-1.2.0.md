# Taskey 1.2.0 — plan and contract

Owner of this file: primary agent. Sub-agents build against it and do not edit it.

## Decisions (made by the user, 2026-12-19)
1. **Autofill uses a saved traveller profile.** Real details, entered once in Settings,
   stored encrypted on the PC (DPAPI, same as the Olostep key). Never card, UPI, bank
   or wallet data — the profile has no field for them.
2. **The simulated wallet is removed.** No fake balance, no invoices, no "paid" state.
   Auto-book now means: open the real provider site, fill the profile, reach the
   provider's payment page, stop. The user pays in that window themselves.
3. **Stop point: the provider's payment page, nothing entered.** Automation never types
   into a payment field and never clicks Pay / Complete booking / Confirm. Enforced by
   `backend/automation/checkout_guard.py`, not by a model.
4. **Release 1.2.0** to the Vercel download page and update feed once tests and build pass.

## Honest limits (must be shown in the UI, not hidden)
- **Trains:** every Indian train ticket is issued through IRCTC, which requires the
  user's own IRCTC login with captcha/OTP. Taskey prefills the journey and hands the
  window to the user at login. It cannot and will not pass a captcha or OTP.
- **Flights:** many sites require OTP login before payment. Same hand-over rule.
- **Any captcha, OTP, login wall or bot check** → state `needs_user`, browser stays
  open, user continues. Never retried around, never spoofed.
- Prices on the provider page can differ from search; the checkout re-reads them.

## File ownership (do not edit files you don't own)
| Stream | Owns |
|---|---|
| **A — primary agent** | `backend/automation/*`, `backend/services/profile.py`, `backend/services/wallet.py` (removal), `backend/main.py`, `backend/services/updates.py`, `release/*`, `download/*`, this file |
| **B — trip/ask agent** | `backend/workflows/trip.py`, `backend/services/ask.py`, `backend/services/documents.py`, `tests/test_trip.py`, `tests/test_ask.py` |
| **C — frontend agent** | everything under `frontend/` |

Shared read-only for B and C: `schemas/models.py`, `providers/*`, `services/olostep.py`,
`services/intelligence.py`, `harness/runtime.py`, `services/events.py`. If B needs a
change there, B reports it rather than editing.

Routers: B exposes `router` objects; the primary agent adds the `include_router` lines
to `main.py`.

---

## API contract (new in 1.2.0)

All under `/api`. Events use the existing `AppEvent` frame over `GET /ws/{id}`, where
`{id}` may be a task id, a trip id or a checkout id.

### Traveller profile — owner A
`GET /api/profile` →
```json
{ "configured": true,
  "profile": { "first_name": "Asha", "last_name": "Rao", "email": "asha@example.com",
               "phone_country_code": "+91", "phone": "9876543210",
               "gender": "female", "date_of_birth": "1995-04-02",
               "nationality": "IN" } }
```
`profile` is `null` when not configured. `gender` is `female|male|other|""`,
`date_of_birth` ISO date or `""` (needed by most flight forms).

`PUT /api/profile` — body is the `profile` object. 422 on invalid email/phone.
`DELETE /api/profile` → `{ "configured": false }`.

### Real checkout — owner A
Replaces `/api/wallet/*` (removed in 1.2.0).

`POST /api/checkout`
```json
{ "kind": "hotel" | "flight" | "train",
  "task_id": "abc123",          // hotel from an existing task, with hotel_id
  "hotel_id": "8775f5149860",
  "offer": { ... }              // OR a flight/train option object from /api/trip or /api/search
}
```
→ `{ "checkout_id": "co_ab12cd34" }`. 409 if no profile is configured
(`detail: "profile_required"`).

`GET /api/checkout/{id}` →
```json
{ "checkout_id": "co_ab12cd34", "kind": "hotel", "provider": "Booking.com",
  "state": "running" | "needs_user" | "at_payment" | "failed" | "stopped",
  "message": "Reached Booking.com's payment page. Enter your payment details there.",
  "url": "https://secure.booking.com/book.html?...",
  "filled_fields": ["first_name", "last_name", "email", "phone"],
  "quoted_price": 69243.0, "currency": "INR",
  "steps": [ { "action": "click:I'll reserve", "decision": "ALLOW",
               "reason": "known non-binding step for Booking.com", "stage": "room_select" } ],
  "screenshots": ["co_ab12cd34-payment.png"],
  "payment_submitted": false, "reservation_created": false }
```
- `at_payment` is the success state: the real provider window is open on its payment
  step. The user pays there. Taskey shows "Finish payment in the Booking.com window".
- `needs_user`: login / OTP / captcha / unreadable page. `message` says which.
- `payment_submitted` and `reservation_created` are always `false` — Taskey never does
  either. Render them as proof.

`POST /api/checkout/{id}/stop` → `{ "state": "stopped" }` — emergency stop, closes
automation (the browser window is left for the user).

Existing hotel flow keeps working: `POST /api/task/{id}/approve` now starts a real
checkout and the task's `checkout` object gains `checkout_id`, `state`,
`filled_fields`, `at_payment`.

### Ask Taskey router — owner B
`POST /api/ask` `{ "text": "..." }` →
```json
{ "route": "hotel" | "flight" | "train" | "trip" | "unsupported",
  "task_id": "abc123",          // route=hotel: existing hotel task pipeline
  "trip_id": "tr_ab12cd34",     // route=trip
  "search": { ...travel.Search fields },  // route=flight|train: pre-filled, ready to POST /api/search
  "message": "..." }            // route=unsupported: what Taskey can't do and why
```
Uses the local LLM through `harness.runtime` to classify and extract; dates are
reconciled in code, never trusted from the model. More than one destination, or the
words trip / itinerary / tour → `trip`.

### Trip planner — owner B
`POST /api/trip` — `multipart/form-data`:
- `file` (optional): `.txt`, `.md`, `.pdf`, `.docx` — the user's list of places
- `text` (optional): the same thing pasted
- `prefs` (JSON string):
```json
{ "origin": "Mumbai", "start_date": "2027-03-10", "travellers": 2,
  "transport": "flight" | "train" | "cheapest" | "fastest",
  "default_nights": 2, "budget_total": 150000, "return_home": true }
```
→ `{ "trip_id": "tr_ab12cd34" }`

`GET /api/trip/{id}` →
```json
{ "trip_id": "tr_ab12cd34", "state": "extracting" | "planning" | "searching" | "ready" | "failed",
  "source": { "kind": "pdf", "name": "europe.pdf", "chars": 1840 },
  "stops": [
    { "index": 0, "city": "Jaipur", "nights": 2, "check_in": "2027-03-10",
      "check_out": "2027-03-12", "attractions": ["Amber Fort", "Hawa Mahal"],
      "hotels": { "status": "done" | "running" | "failed" | "pending",
                  "task_id": "abc123", "top": ["<Hotel>"], "notice": "" } } ],
  "legs": [
    { "index": 0, "from": "Mumbai", "to": "Jaipur", "date": "2027-03-10",
      "mode": "flight" | "train", "status": "done" | "running" | "failed" | "pending",
      "options": [ { "id": "...", "provider": "ixigo", "carrier": "IndiGo",
                     "depart": "06:10", "arrive": "08:05", "duration_min": 115,
                     "price": 4520, "currency": "INR", "book_url": "https://...",
                     "bookable": true } ],
      "chosen": "<option id or null>", "notice": "" } ],
  "agents": ["<AgentState>"],
  "totals": { "transport": 18240, "stays": 61200, "grand": 79440,
              "estimated": true, "within_budget": true },
  "notices": ["Trains need your IRCTC login at checkout."] }
```
- Stops come from the document, in the document's order unless the user asked to
  optimise. `nights` defaults to `prefs.default_nights` unless the doc says otherwise.
- Legs connect origin → stop 1 → … → stop N (→ origin if `return_home`).
- Every leg and every stop is its own agent run, so the tray shows one agent per leg
  and per city working in parallel. Agent ids: `trip_planner`, `leg_0..n`, `stay_0..n`,
  `budget`.
- Hotels per stop reuse the existing hotel pipeline (Booking.com + Google Hotels via
  Olostep), searching near the stop's attractions.
- Transport per leg reuses `providers/travel.py` (ixigo flights / trains).
- Nothing here books anything. Each option's "Book" goes to `POST /api/checkout`.

`POST /api/trip/{id}/choose` `{ "leg": 0, "option_id": "..." }` or
`{ "stop": 1, "hotel_id": "..." }` → updated trip.

### Events added
`trip_created`, `document_parsed`, `stop_planned`, `leg_search_started`,
`leg_search_completed`, `stay_search_started`, `stay_search_completed`,
`budget_checked`, `trip_ready`, `checkout_started`, `checkout_step`,
`checkout_needs_user`, `checkout_at_payment`, `checkout_failed`.

---

# PIVOT (user, 2026-12-19): Taskey is a HARNESS, not a booking site

Like OpenAI Skydive: the user states only a **goal** ("write an email to Priya saying
I'll be late and send it"), and Taskey uses the desktop freely to achieve it.
Travel (hotels, flights, trains, trip planner, checkout) stays as **one skill**
inside the harness. It is not the product's identity and not the home screen.

## How it works
- Desktop control is **freefall 0.3.0** (MIT, github.com/walidboulanouar/freefall),
  installed in its own venv at `.cache/freefall-venv` (its deps are pinned exactly and
  must not mix with Taskey's). Config: `.cache/freefall.toml`.
- Model: **local `ollama:qwen3.5:4b`** (user's choice). Measured 2026-12-19: plans
  quickly (~1.6 s/turn warm, ~23 s first turn) but **plans poorly** - for "open
  Notepad and type X" it pressed Win and typed X into Start search, then claimed
  success. The model is one setting; the UI must not overstate reliability.
- Taskey runs `freefall run --text <goal>` as a subprocess, parses its step stream,
  and relays freefall's safety confirmations to the UI.
- **freefall's safety gate asks before:** sending a message or email, deleting,
  purchases/payments, entering credentials, quitting apps, closing windows/tabs, and
  typing a line break (which can send). Taskey shows each as an Approve / Deny
  card. **Taskey never answers yes on its own.** No answer within 60 s = no.
- **Esc twice anywhere stops everything** (freefall's input hook). Plus the UI Stop.
- Modes: `dry-run` (plans only, injects nothing - the default) and `live` (real
  keyboard/mouse). Live needs an explicit user click each run.
- A "done" result is the model's own claim. In dry-run nothing happened. The UI
  must label it "Taskey reports: ..." - never "Completed" as verified fact.

## API contract - owner A (primary agent)
`POST /api/goal` `{ "goal": "...", "mode": "dry-run" | "live" }` → `{ "goal_id": "g_ab12cd34" }`
409 if another goal is running (one desktop, one driver).

`GET /api/goal/{id}` →
```json
{ "goal_id": "g_ab12cd34", "goal": "Open Notepad and type hello", "mode": "live",
  "state": "starting" | "running" | "needs_confirmation" | "done" | "stopped" | "failed",
  "model": "ollama:qwen3.5:4b",
  "turns": 2,
  "steps": [ { "id": "1.1", "command": "press win", "gate": "allow",
               "gate_reason": "", "posted": true, "ms": 23610 },
             { "id": "1.2", "command": "type \"hello\"", "gate": "confirm",
               "gate_reason": "the focused element is unknown", "posted": false, "ms": 23750 } ],
  "confirmation": { "id": 3, "action": "type \"hello\"", "reason": "the focused element is unknown",
                    "asked_at": "2026-12-19T13:10:00Z", "expires_in_s": 60 } ,
  "result": "Notepad opened and text typed successfully",
  "error": null, "started_at": "...", "finished_at": "..." }
```
`confirmation` is `null` unless `state` is `needs_confirmation`.
In `dry-run`, `posted` is always `false`.

`POST /api/goal/{id}/confirm` `{ "approve": true | false }` → snapshot.
`POST /api/goal/{id}/stop` → snapshot (kills the run; Esc-twice also works).
`GET /api/goals` → last 20 runs, newest first (snapshots without steps).
`GET /api/harness` → `{ "available": true, "freefall_version": "0.3.0",
  "model": "ollama:qwen3.5:4b", "model_reachable": true, "notes": ["..."] }`

Events on `/ws/{goal_id}`: `goal_started`, `goal_step`, `goal_confirmation_required`,
`goal_confirmation_answered`, `goal_done`, `goal_failed`, `goal_stopped`.
