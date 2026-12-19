"""Booking *preparation* summary.

Spec section 20: label this clearly as a preparation summary, never as a reservation
receipt. It states plainly that no payment was made and no reservation submitted.
"""
from __future__ import annotations

import html
from urllib.parse import urlsplit
from datetime import datetime, timezone
from typing import Any

CSS = """
:root{--bg:#080A0F;--surface:#10131B;--elev:#171B26;--accent:#818CF8;
--accent2:#5EEAD4;--text:#F8FAFC;--muted:#94A3B8;--ok:#34D399;--warn:#FBBF24;--err:#F87171}
*{box-sizing:border-box}
body{margin:0;padding:48px 24px;background:var(--bg);color:var(--text);
font:15px/1.6 'Inter',-apple-system,Segoe UI,sans-serif}
.wrap{max-width:780px;margin:0 auto}
h1{font-size:30px;font-weight:600;letter-spacing:-.02em;margin:0 0 4px}
.sub{color:var(--muted);margin:0 0 32px}
.badge{display:inline-block;padding:4px 10px;border:1px solid var(--accent);
border-radius:999px;color:var(--accent);font-size:11px;letter-spacing:.08em;
text-transform:uppercase;margin-bottom:20px}
section{background:var(--surface);border:1px solid #1e2330;border-radius:14px;
padding:24px;margin-bottom:16px}
h2{font-size:12px;letter-spacing:.1em;text-transform:uppercase;color:var(--muted);
margin:0 0 16px;font-weight:600}
table{width:100%;border-collapse:collapse}
td{padding:9px 0;border-bottom:1px solid #1b2130;vertical-align:top}
tr:last-child td{border-bottom:none}
td:first-child{color:var(--muted);width:42%}
td:last-child{text-align:right;font-variant-numeric:tabular-nums}
.total td{font-weight:600;font-size:17px;color:var(--accent2);
border-top:1px solid #2a3142;padding-top:14px}
.est{color:var(--warn);font-size:12px}
.notice{background:#1a1410;border:1px solid var(--warn);border-radius:12px;
padding:18px 20px;color:#fcd9a0}
.notice strong{color:var(--warn)}
ul{margin:0;padding-left:18px;color:var(--muted)}
li{margin-bottom:6px}
a{color:var(--accent);word-break:break-all}
.flag{color:var(--warn)}
.foot{color:#5b6476;font-size:12px;text-align:center;margin-top:28px}
"""


def _row(label: str, value: Any, cls: str = "") -> str:
    attr = f' class="{cls}"' if cls else ""
    return f"<tr{attr}><td>{html.escape(label)}</td><td>{value}</td></tr>"


def render_summary(task: Any) -> str:
    hotel = next((h for h in task.hotels if h.id == task.approved_hotel_id), None)
    if hotel is None:
        hotel = task.recommendations.get("best_overall")
    req = task.requirements
    co = task.checkout or {}
    now = datetime.now(timezone.utc).strftime("%d %b %Y, %H:%M UTC")

    if hotel is None:
        return (f"<!doctype html><meta charset='utf-8'><style>{CSS}</style>"
                "<div class='wrap'><h1>No selection prepared</h1>"
                "<p class='sub'>Taskey has not prepared a booking for this task.</p></div>")

    cur = html.escape(hotel.currency)
    source = html.escape(hotel.source_url)
    try:
        parsed = urlsplit(hotel.source_url)
        if parsed.scheme in ("http", "https") and parsed.hostname:
            source = f'<a href="{source}" rel="noreferrer">{source}</a>'
    except ValueError:
        pass
    money = lambda v: f"{cur} {v:,.0f}" if isinstance(v, (int, float)) else "&mdash;"

    charge_rows = ""
    for c in hotel.charges:
        cls = "est" if c.confidence in ("estimated", "conditional") else ""
        note = f' <span class="est">({c.confidence})</span>' if cls else ""
        charge_rows += _row(c.label + ("" if not c.source else ""), money(c.amount) + note)

    flags = ""
    if hotel.missing_financials:
        items = "".join(
            f"<li class='flag'>{html.escape(m.replace('_', ' '))}</li>"
            for m in hotel.missing_financials
        )
        flags = f"<section><h2>Incomplete information</h2><ul>{items}</ul></section>"

    why = ""
    if task.explanation:
        items = "".join(f"<li>{html.escape(line)}</li>" for line in task.explanation)
        why = f"<section><h2>Why Taskey chose this</h2><ul>{items}</ul></section>"

    itinerary = ""
    if task.route_order:
        items = "".join(
            f"<li>{i}. {html.escape(name)}</li>"
            for i, name in enumerate(task.route_order, 1)
        )
        itinerary = f"<section><h2>Suggested visiting order</h2><ul>{items}</ul></section>"

    quoted = co.get("quoted_price")
    revalidation = ""
    if quoted:
        changed = co.get("price_changed")
        revalidation = _row(
            "Price re-read on provider page",
            money(quoted) + (" <span class='est'>(changed since research)</span>"
                             if changed else ""),
        )

    def _text(value: Any, fallback: str = "&mdash;") -> str:
        return html.escape(str(value)) if value else fallback

    return f"""<!doctype html><html><head><meta charset="utf-8">
<title>Booking preparation summary &mdash; {html.escape(hotel.name)}</title>
<style>{CSS}</style></head><body><div class="wrap">
<div class="badge">Booking preparation summary</div>
<h1>{html.escape(hotel.name)}</h1>
<p class="sub">Prepared by Taskey &middot; {now}</p>

<section><h2>Booking details</h2><table>
{_row("Provider", html.escape(hotel.provider))}
{_row("Destination", _text(req.city))}
{_row("Check-in", _text(req.check_in))}
{_row("Check-out", _text(req.check_out))}
{_row("Nights", req.nights or "&mdash;")}
{_row("Guests", f"{req.guests or '&mdash;'} &middot; {req.rooms} room(s)")}
{_row("Room type", _text(hotel.room_type))}
{_row("Rating", f"{hotel.rating}/5 ({hotel.review_count:,} reviews)" if hotel.rating and hotel.review_count else "&mdash;")}
{_row("Cancellation", html.escape(hotel.cancellation_policy or "Not stated"))}
{_row("Data mode", hotel.data_mode.value.upper())}
{_row("Retrieved at", hotel.retrieved_at.strftime("%d %b %Y, %H:%M UTC"))}
</table></section>

<section><h2>Price breakdown</h2><table>
{_row("Base price", money(hotel.base_price))}
{charge_rows}
{_row("Booking total at research time", money(hotel.booking_total))}
{revalidation}
<tr class="total"><td>Estimated effective cost at research time</td><td>{money(hotel.effective_total)}</td></tr>
</table>
<p class="est">Transport figures are straight-line estimates, not quoted fares.</p>
</section>

{flags}{why}{itinerary}

<section><h2>Preparation status</h2><table>
{_row("Research completed", "&#10003;")}
{_row("Price comparison completed", "&#10003;")}
{_row("Search result checks", html.escape(hotel.verification.value if hotel.verification else "not run"))}
{_row("Booking details prepared", "&#10003;" if co else "not run")}
{_row("Commitment boundary", "stopped" if co.get("boundary_reached") else "&mdash;")}
{_row("Payment", "<span class='flag'>Pending &mdash; intentionally disabled</span>")}
</table></section>

<div class="notice">
<strong>No payment has been made. No reservation has been submitted.</strong><br>
This document is a booking preparation summary produced for a demonstration. It is
not a reservation, confirmation or receipt, and it creates no financial or
contractual obligation. Final submission and payment were intentionally disabled.
</div>

<section><h2>Source</h2>
<p>{source}</p>
</section>

<p class="foot">Taskey &middot; prepared {now}</p>
</div></body></html>"""
