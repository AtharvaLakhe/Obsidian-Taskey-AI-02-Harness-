# Taskey — product spec (agent-readable condensation)

Source of truth: the 30-section `Taskey.md` brief. This file preserves every
actionable requirement in dense form for dev agents. Prose and layout examples from
the original are compressed; requirements are not.

## 1. Identity
- Project: **Taskey**. Application name: **Taskey**.
- Tagline: "You ask. Taskey takes care of the rest." / "From intention to execution."
- Category: autonomous agentic AI personal assistant.
- Primary demo: hotel research, comparison, automated checkout preparation.
- Architecture must stay extensible past hotels (flights, trains, restaurants).

## 2. Development priorities
**P0 (essential):** DSH integration, natural-language input, real website browsing,
real browser automation, actual hotel results, multiple specialized agents,
multi-provider comparison, hidden charge analysis, intelligent recommendation,
live agent activity tray, user approval checkpoint, automated navigation toward
checkout, mandatory stop before payment, polished functional interface.

**P1:** cinematic startup animation, voice input, interactive map, geographic
optimization, dynamic clarification forms, animated agent dependency graph,
floating approval widget, live browser preview, saved traveller profiles,
downloadable booking preparation summary.

**P2:** light/dark mode, search history, agent analytics, token dashboard, more
booking categories, personalization, desktop packaging.

Rule: finish P0 before P1. Never trade real browser automation for decorative UI.

## 3. Stack
Frontend: React, Vite, TypeScript, Tailwind, Motion, Lucide, React Flow, Zustand.
Backend: Python, FastAPI, Pydantic, AsyncIO, WebSockets, SQLite/local persistence.
AI: DeepSeek Harness, DSH SDK, DSH native subagents, MCP tools, structured JSON.
Browser: Playwright, Chromium, DOM extraction, accessibility-based identification.
Geo: Leaflet, OpenStreetMap, geocoding, distance matrices, light route optimization.
Voice: Web Speech API.

Localhost web app, desktop-style UI, single-machine demo. No microservices, no cloud,
no auth system, no production deploy config.

## 4. Core user journey (22 steps)
Launch, animation, command bar, type or speak request, understand, extract
requirements, identify gaps, ask only necessary clarifications, load traveller
preferences, generate plan, activate agents, launch real browser, visit real booking
sites, enter search params, search, extract real results, compare price and rating,
analyze extra charges, evaluate geography, rank, independently verify shortlist,
present recommendations, request approval, navigate booking flow, stop before
payment, checkout-ready summary.

The whole workflow must be observable in the UI.

## 5. AgentRuntime abstraction
Operations: `initialize_runtime`, `create_session`, `create_agent`, `delegate_task`,
`execute_tool`, `receive_events`, `cancel_task`, `resume_task`, `shutdown_runtime`.

These are application-level; map them to real supported DSH functionality. Do not
invent SDK methods. Max 25 min on initial integration. Smoke test must prove:
runtime starts, model receives request, task delegates, tool invokes, structured
results return, activity visible in frontend.

Fallback runtime must be clearly identified and never presented as genuine DSH.

## 6. Agents (6 AI roles + 1 deterministic controller)
Each agent carries: name, id, responsibility, current task, allowed tools, status,
start time, completion time, input, structured output, error, retry count.

- **01 TASKEY ORCHESTRATOR** — plan, assign, trigger parallel research, monitor,
  collect, coordinate verification, manage checkpoints, handle interruptions, present.
- **02 RESEARCH** — identify providers, launch research tasks, navigate real sites,
  apply filters, retrieve properties, extract listings, preserve source URLs, record
  timestamps, detect incomplete info, combine across providers. Concurrent
  per-provider workers.
- **03 FINANCIAL INTELLIGENCE** — base price, nights, taxes, service fees, cleaning
  fees, resort fees, mandatory charges, local taxes, breakfast, currency conversion,
  local transport estimate, cancellation terms.
  `Booking Total = Base + Confirmed Mandatory Charges`
  `Effective Trip Cost = Booking Total + Transport + Relevant Extras`
  Separate confirmed / conditional / estimated. Flag missing. **Never invent charges;
  never assume unknown charges are zero.**
- **04 LOCATION AND ITINERARY** — extract destinations, geocode, hotel coords,
  distances, travel times, transit connectivity, optimized visiting order, transport
  cost, recommend most convenient. Label straight-line figures as estimates.
- **05 DECISION AND REVIEW** — hard constraints first, then score.
  Weights: effective cost 30%, rating/review reliability 25%, location 20%,
  amenities 10%, cancellation flexibility 10%, provider reliability 5%.
  User-adjustable. Normalize all metrics. Output three picks: Best Overall, Best
  Value, Best Location, each with evidence-based explanation using only collected or
  clearly-labelled estimated numbers.
- **06 VERIFICATION** — revisit provider; check hotel, destination, dates, guests,
  availability, room type, current price, taxes, cancellation, budget compliance,
  provider authenticity, source URL. Return one of VERIFIED, PARTIALLY_VERIFIED,
  PRICE_CHANGED, UNAVAILABLE, REQUIRES_USER_INPUT, VERIFICATION_FAILED.
  Never fabricate a successful verification.
- **EXECUTION CONTROLLER (deterministic)** — browser lifecycle, permissions,
  workflow state, approval validation, allowed booking navigation, payment boundary
  enforcement, emergency stop, error recovery. Agents request actions through
  structured tools; the controller decides whether each is allowed.

## 7. Real browsing (highest-priority feature)
Candidate providers: Booking.com, Agoda, Expedia, Google Hotels, MakeMyTrip, Goibibo,
Hotels.com, direct hotel sites. **Select at least two that actually permit access and
work reliably.** Prefer official APIs when available.

Capabilities required: open pages, click search inputs, enter destination, select
dates, guests, rooms, apply filters, read results, extract prices, property details,
ratings, cancellation policies, open hotel pages, navigate permitted booking steps,
detect commitment boundary.

Visible Chromium during demo. Isolated browser profile. Semantic and accessible
selectors with fallbacks. Reasonable timeouts, capped retries. Accessibility
snapshots where useful.

**Forbidden:** bypassing login, CAPTCHA, OTP, anti-automation or provider
restrictions. Offer manual takeover when human interaction is mandatory. On provider
failure, continue with others — never silently substitute fabricated data.

## 8. Live browser view
Panel shows: active provider, current page, browser activity, current action, last
successful action, extracted data, provider status, loading status.
Mode A: real visible Chromium via Playwright. Mode B: periodic screenshot preview.
Controls: View Browser, Pause, Resume, Take Control, Return Control, Stop Task.
Mask sensitive info; never expose identity or credentials in previews.

## 9. Payment and reservation boundary
**Never execute a real payment or create a binding reservation.**

Allowed: search real sites, open listings, non-binding selection, navigate permitted
pages, prepare local demo traveller details, fill authorized non-sensitive draft
fields, read summaries, identify payment methods, retrieve final quote.

Must stop before: confirming a paid booking, pay-at-property reservation,
non-refundable reservation, binding free reservation, submitting payment details,
wallet deduction, bank transaction, deposit, purchase confirmation, accepting
financial obligation, irreversible booking request.

Some sites create the reservation BEFORE the payment screen — detect and stop at the
earlier commitment point.

Implement in deterministic code with explicit per-provider allowed transitions. Do
not rely on the model to recognize financial actions. When ambiguous, stop and show
the summary. Disable unrestricted browser actions at the boundary.

Terminal state: **CHECKOUT_READY**, showing "Your booking is ready for review." and
"Final submission and payment have been intentionally disabled for this
demonstration."

Never display a fake confirmation, PNR, receipt or completed payment.

## 10. Checkpoints and states
CP01 request received, CP02 requirements extracted, CP03 missing info resolved,
CP04 preferences loaded, CP05 plan generated, CP06 research started, CP07 real
results collected, CP08 normalized and deduplicated, CP09 constraints applied,
CP10 financial analysis, CP11 geographic analysis, CP12 ranked, CP13 verified,
CP14 recommendation presented, CP15 approval received, CP16 provider opened,
CP17 price revalidated, CP18 checkout steps prepared, CP19 boundary detected,
CP20 summary generated.

Each has: id, status, timestamp, responsible agent, output, error, next action.

States: IDLE, UNDERSTANDING, NEEDS_INFORMATION, PLANNING, RESEARCHING, ANALYZING,
VERIFYING, WAITING_FOR_APPROVAL, PREPARING_CHECKOUT, WAITING_FOR_USER,
CHECKOUT_READY, PAUSED, FAILED, CANCELLED.

Prevent unauthorized transitions. Allow pause and resume from safe states.

## 11. Visual direction
Premium AI-native desktop. Cinematic, minimal, travel-inspired. Large elegant type,
generous negative space, controlled lighting, subtle animated backgrounds, smooth
micro-interactions, consistent spacing, refined shadows, thin borders, minimal icons,
high-quality transitions.

Avoid: admin dashboards, large nav menus, rectangular card soup, neon excess,
glassmorphism excess, clutter, fake statistics, generic AI styling, gradient spam.

Palette: bg `#080A0F`, surface `#10131B`, elevated `#171B26`, accent `#818CF8`,
accent2 `#5EEAD4`, text `#F8FAFC`, muted `#94A3B8`, success `#34D399`,
warning `#FBBF24`, error `#F87171`.

Fonts: Inter / Manrope / Geist / Space Grotesk — one coherent system.
Must look compelling projected on a large screen.

## 12. Startup animation
2.5 to 3s, original, travel-themed. Glowing point, aircraft on a curved route, route
across a minimal globe, path becomes the Taskey brand mark, logo resolves into the
command interface. SVG motion paths plus CSS plus Motion. Skippable. No generic
spinner. Start backend init during the animation.
Co-brand: as the route resolves into the brand mark, show a "TASKEY × OLOSTEP" lockup (Olostep is the data-layer sponsor). Taskey stays primary; OLOSTEP in the secondary accent.

## 13. Home screen
Extremely clean. Centered command bar is the visual focus.
Header: Taskey, Activity, settings. Hero: sparkle mark, "Where are we going?",
subline. Command bar with mic and submit. Category row: Hotels / Flights / Trains /
Restaurants. Example prompt. Footer: System Online, Agent Tray toggle.

Features: natural-language input, voice, animated placeholder suggestions, multiline,
submit button, keyboard submit, editable requirements, recent searches, category
shortcuts, examples.

Label unsupported categories as future or research-only. No non-functional controls
pretending to support a full booking workflow.

## 14. Dynamic clarification
Extract what is present, generate only the missing controls. Mandatory: check-in,
check-out, guests, rooms. Optional chips: breakfast, free cancellation, min rating,
near city center, near transport, accommodation type.

Provide calendar pickers, dropdowns, preference chips, budget controls, guest
selectors, editable extracted-requirement cards.

Never re-ask an answered question. Start research as soon as mandatory info exists.

## 15. Live agent tray
Collapsible, reachable from every screen. Lists all agents with icon, name, current
task, status, progress, elapsed, findings, errors, tool usage.

Status colors: green done, blue working, orange waiting, red failed, gray pending.
Stats: providers searched, properties discovered, eligible properties, elapsed.
Controls: View Graph, Pause, Stop.

Use real execution data. Animate state transitions. Expandable per-agent execution
history. Never expose private model reasoning, credentials or personal data.

## 16. Live agent graph
React Flow. USER REQUEST to MASTER AGENT to (RESEARCH | FINANCIAL | GEOGRAPHIC) to
DECISION to VERIFICATION to USER APPROVAL to BROWSER EXECUTION to CHECKOUT READY.

Animated edges during real execution, pulsing active nodes, green completed, error
indicators, expandable task details, live status, timestamps, zoom and pan.
Accurately reflect parallel versus dependent work. Never animate inactive work as
running.

## 17. Comparison screen
Top three verified options with: hotel name, provider, image, rating, review count,
room type, nights, base price, taxes, mandatory charges, total quoted, transport
estimate, cancellation terms, distance to destinations, amenities, source URL,
search timestamp.

Comparison table rows: base fare, mandatory charges, transport estimate, effective
total, rating, daily travel minutes.

Highlight the pick. Section titled "Why Taskey chose this" with evidence-based
reasoning. Optimization selector: Cheapest, Highest rated, Best location, Balanced,
Most flexible — recalculates immediately. Never hardcode example values.

## 18. Map and itinerary
Leaflet. Candidate hotel markers, user destinations, selected hotel, estimated
routes, distances, travel times, suggested daily order.
Nearest-neighbour or similar route optimization. Distinguish real routes from
straight-line estimates. Geography feeds ranking.

## 19. Floating approval widget
Floats above content, draggable, minimizable, shows verified booking info, explains
the recommendation, shows warnings, has a visible stop control.

Shows: destination, nights, guests, hotel, rating, reviews, accommodation total,
transport estimate, effective cost, constraint checkmarks.
Actions: Compare, Reject, Continue to Checkout.

On Continue: open real provider page, revalidate listing and price, navigate
permitted steps, prepare booking, stop before commitment, show summary.
If price or conditions changed, pause and notify.

## 20. Checkout-ready screen
Checkmark, "Your booking is ready", hotel, provider, dates, guests, verified total,
progress rows (research / comparison / details prepared / payment pending), and
"No payment has been made. No reservation has been submitted."
Actions: View Provider, Download Summary.

Downloadable PDF or HTML containing hotel, provider, booking details, price
breakdown, recommendation explanation, itinerary, source links, preparation
timestamp. Label it a booking preparation summary, never an official receipt.

## 21. Event system
WebSockets or SSE. Event shape:
`{task_id, agent_id, agent_name, event_type, status, message, provider, timestamp, data}`

Types: task_created, intent_extracted, clarification_required, agent_started,
agent_completed, agent_failed, browser_opened, provider_search_started,
provider_search_completed, listing_discovered, price_extracted, fee_detected,
route_calculated, ranking_completed, verification_completed, approval_requested,
approval_received, checkout_preparation_started, commitment_boundary_detected,
checkout_ready, task_paused, task_cancelled.

All visual activity must be driven by observable events. Keep a short event history.

## 22. Demo reliability — two data modes
**LIVE MODE:** real site interaction, current info, real prices, live agent execution.
**RECORDED DATA MODE:** previously captured real results with original timestamps and
links, genuine analysis and ranking, visibly labelled.

Recorded mode must never be silently presented as live. On provider failure during
the presentation, show the real failure and let the presenter explicitly choose
recorded data. The primary demo attempts live operation.

## 23. Test checklist (20 items)
Launch, NL request interpreted, missing dates trigger calendar, real browser opens,
navigates a real site, real results extracted, multi-provider comparison, accurate
financial math, unknown charges identified, tray events match real execution, ranked
recommendations, hotels on map, approval widget shows selection, approval opens
correct listing, price change triggers revalidation, automation stops before payment,
emergency stop works, no real reservation created, summary accurate, static demos
clearly distinguished from live.

**Test the commitment guard with local fixture pages only. Never with real purchases.**

## 24. Deliverables
Working source, frontend, backend, real DSH integration, multi-agent workflow, live
browser automation, provider adapters, price comparison engine, geographic
optimization, agent tray, agent visualization, approval widget, checkout prep,
payment guard, downloadable summary, one-command launcher, `.env.example`, README,
demo script, known limitations, tested provider list.

Windows launch script. Demoable without manually starting many processes.

## 25. Non-negotiables
Build immediately. Do not over-document. Do not stop at planning. Do not ship only a
pretty frontend. Do not simulate agent activity. Do not fabricate prices, ratings or
confirmations. Do not replace real browsing with mockups. Do not execute payments. Do
not create reservations. Do not use real identity documents. Do not bypass provider
auth. Do not silently substitute recorded data. Do not overengineer infra. Do not
leave core buttons disconnected. Do not expose API keys in frontend. Do not claim
untested integrations work.

Use synthetic traveller profiles. Keep credentials in env vars. Maintain PROGRESS.md
with completed features, in-progress work, remaining time, blockers, tested providers,
known limitations.

## 26. Success criteria
A judge watches: animated launch, NL request, DSH coordinating specialized agents, a
real browser visiting real booking sites, genuine hotel data extracted, the tray
showing agents working independently, extra costs identified and options compared, a
map evaluating convenience, a recommended property with explanation, approval via the
floating widget, automated navigation of the real booking flow, a safe stop before
payment, an accurate checkout-ready summary.

Three communicated capabilities: **INTELLIGENCE** (understanding the objective),
**AUTONOMY** (acting across real websites), **CONTROL** (checkpoints and human
approval).
