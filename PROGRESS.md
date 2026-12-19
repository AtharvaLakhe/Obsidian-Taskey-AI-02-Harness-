# Taskey — progress

Budget: 300 min. Started 2026-12-19.

## Verified working (evidence, not claims)

| Thing | Evidence |
|---|---|
| **Olostep auth + API** | `POST /v1/scrapes` → HTTP 200, 4.3s, markdown returned. 1 credit. |
| **Olostep → Booking.com** | 122,420 chars of real London search results, 68 `Rs.` prices. |
| **Olostep → Hotels.com** | 6,244 chars, 21 real prices. Second independent provider. |
| **Booking.com parser** | 20/20 listings with price, rating, reviews, room type, distance, image, tax status. Real hotels: AMTD Dao by Dorsett ₹83,977 · Millennium Gloucester ₹83,852 · Royal National ₹108,301. |
| **Local LLM tool-calling** | `qwen3.5:4b` via Ollama returned correct `search_hotels` args in 10.9s cold. |
| **Playwright** | 1.66.1 + Chromium present locally. |

## Credits
500 free tier. **Used: 3.** Remaining: 497. Disk cache at `.cache/olostep/` — cached
calls cost 0 and are labelled `cache hit` in the tray.

## Architecture decisions that changed during build
- **llm_extract abandoned for search pages.** Olostep returned `504 upstream_timeout`
  on Booking.com's 120KB search page. Replaced with: Olostep fetches markdown
  (1 credit), deterministic Python parses it (free, exact). This is strictly better —
  500 page fetches instead of 50 extractions, and prices are never a model's
  paraphrase of a number. `llm_extract` stays available for irregular pages.
- **Agoda dropped.** `504 upstream_timeout`, twice. Booking.com + Hotels.com are the
  two independent providers required by spec section 7.
- **Locale matters.** `country="IN"` returns Hindi (`.hi.html`) pages. Use
  `searchresults.en-gb.html` + `lang=en-gb` + `country="GB"` +
  `selected_currency=INR`, which yields English pages with `Rs.` prices.

## In progress
- DSH Python SDK install + custom provider pointed at local Ollama.

## Not started
Agents, event bus, FastAPI, ranking engine, geo agent, Playwright checkout guard,
fixtures for guard testing, frontend.

## Blockers
- **Olostep Agents API** (scheduled research agents) is open only to select
  customers — cannot call it. DSH subagents fill that role instead.

## Tested providers
- **Booking.com** — WORKING via Olostep. Real structured data, 20/20 field coverage.
- **Hotels.com** — WORKING via Olostep. Parser not yet written.
- **Agoda** — FAILS (504 upstream_timeout). Not used.

## Known limitations
- Booking.com shows "Sign in for this members-only price" on ~10/20 listings. Flagged
  as `price_requires_member_sign_in` rather than treated as a confirmed price.
- Ratings normalised from Booking's /10 to /5 for cross-provider comparison.
- Distance from centre is Booking's own figure, converted miles→km.
