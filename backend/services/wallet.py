"""Local simulated wallet. Only the search pipeline can create offers."""
import json
import math
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from datetime import datetime
from html import escape

from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from paths import CACHE

router = APIRouter(prefix="/api/wallet")
STARTING_BALANCE = 100_000


@contextmanager
def transaction():
    CACHE.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(CACHE / "wallet.sqlite3", timeout=8)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS account(id INTEGER PRIMARY KEY, balance INTEGER NOT NULL)")
        db.execute("INSERT OR IGNORE INTO account VALUES (1, ?)", (STARTING_BALANCE,))
        db.execute("""CREATE TABLE IF NOT EXISTS offers(
            id TEXT PRIMARY KEY, details TEXT NOT NULL, expires INTEGER, paid_at TEXT)""")
        yield db


def over_budget(total, cap):
    return (f"Lowest group total ₹{total:,.0f} exceeds your ₹{cap:,.0f} limit by ₹{total-cap:,.0f}. "
            "No wallet payment was made. Change the search or raise the limit.")


def issue(offers):
    with transaction() as db:
        now = int(time.time())
        db.execute("DELETE FROM offers WHERE paid_at IS NULL AND expires <= ?", (now,))
        for offer in offers:
            offer["id"] = uuid.uuid4().hex
            db.execute("INSERT INTO offers VALUES (?, ?, ?, NULL)",
                       (offer["id"], json.dumps(offer), now + 1800))


def balance(db):
    return db.execute("SELECT balance FROM account WHERE id=1").fetchone()[0]


@router.get("")
def summary():
    with transaction() as db:
        history = [dict(json.loads(data), paid_at=stamp) for data, stamp in db.execute(
            "SELECT details, paid_at FROM offers WHERE paid_at IS NOT NULL ORDER BY paid_at DESC")]
        return dict(balance=balance(db), history=history)


class Funds(BaseModel):
    amount: int = Field(gt=0, le=10_000_000, strict=True)


@router.post("/top-up")
def add(body: Funds):
    with transaction() as db:
        db.execute("UPDATE account SET balance=balance+? WHERE id=1", (body.amount,))
        return dict(balance=balance(db))


@router.post("/pay/{offer_id}")
def pay(offer_id: str):
    with transaction() as db:
        row = db.execute("SELECT details, expires, paid_at FROM offers WHERE id=?", (offer_id,)).fetchone()
        if not row or (not row[2] and row[1] <= time.time()):
            raise HTTPException(409, "This price expired after 30 minutes. Search again for a fresh price.")
        offer, stamp = json.loads(row[0]), row[2]
        if not stamp:
            total = max(offer["amount"], offer.get("trip_total", 0))
            if offer.get("budget_total") is not None and total > offer["budget_total"]:
                raise HTTPException(409, over_budget(total, offer["budget_total"]))
            if offer["amount"] > balance(db):
                return dict(**offer, status="short", balance=balance(db))
            stamp = datetime.now().astimezone().isoformat()
            db.execute("UPDATE account SET balance=balance-? WHERE id=1", (offer["amount"],))
            db.execute("UPDATE offers SET paid_at=? WHERE id=?", (stamp, offer_id))
        return dict(**offer, status="paid", balance=balance(db), paid_at=stamp)


@router.get("/invoice/{offer_id}", response_class=HTMLResponse)
def invoice(offer_id: str):
    with transaction() as db:
        row = db.execute("SELECT details, paid_at FROM offers WHERE id=? AND paid_at IS NOT NULL",
                         (offer_id,)).fetchone()
    if not row:
        raise HTTPException(404, "No paid invoice found.")
    item = json.loads(row[0])
    ref = item["id"][:12].upper()
    details = [("Issued", datetime.fromisoformat(row[1]).strftime("%d %b %Y, %H:%M %z")),
               (item["category"], item["name"]), ("Destination / route", item["trip"]),
               ("When", item["date"]), ("People", item["people"]), ("Price basis", item["basis"])]
    if item.get("budget_total") is not None:
        details.extend([("Group total", f"₹{item['trip_total']:,}"),
                        ("Budget", f"₹{item['budget_total']:,}"),
                        ("Under budget", f"₹{item['budget_total'] - item['trip_total']:,}")])
    lines = "".join(f"<p>{escape(label)}<br><b>{escape(str(value))}</b></p>" for label, value in details)
    return HTMLResponse(f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Taskey · Sample invoice {ref}</title>
    <style>body{{max-width:560px;margin:5% auto;padding:24px;color:#133c3c;font:16px/1.5 system-ui}}
    h1{{font:38px Georgia}}p{{border-top:1px solid #ccdeda;padding-top:12px}}
    button{{padding:12px 24px;background:#12504d;color:white;border:0;border-radius:10px;cursor:pointer}}
    @media print{{button{{display:none}}}}</style>
    <body><strong>Taskey x olostep</strong> · {ref}<h1>Sample invoice</h1>
    Simulated wallet payment only. No real reservation, ticket or charge.
    {lines}<h2>Paid · ₹{item['amount']:,}</h2>
    <button onclick="window.print()">Print / Save PDF</button></body></html>""",
    headers={"Cache-Control": "no-store"})


def fetch_problem(client, url=None):
    if client.use_cache:
        return "There is no recording for this search. Switch to Live in Settings."
    code = next((c.http_status for c in reversed(client.calls)
                 if url is None or c.target_url == url), None)
    if code in (401, 403):
        return "Olostep denied access. Check the key and account permissions in Settings."
    if code == 402:
        return "Olostep requires more credits. Check your Olostep balance before retrying."
    if code == 429:
        return "Olostep reached its request limit. Wait a minute and retry."
    if code == 200:
        return "Olostep returned an unreadable response. Retry or check the provider directly."
    if code:
        return f"Olostep could not load the provider page (HTTP {code}). Try again later."
    return "Olostep did not return a page. Check your connection and retry."


def hotel_offers(task):
    req = task.requirements
    if task.data_mode.value != "live" or task.stopped:
        return {"why": "Auto-book needs an active search using live data."}
    try:
        start, end = (datetime.fromisoformat(d).date() for d in (req.check_in, req.check_out))
        if not datetime.now().date() <= start < end:
            raise ValueError
    except (ValueError, TypeError):
        return {"why": "Choose a current check-in date and a later check-out date."}
    excluded = {h["hotel_id"]:h["reason"] for h in task.rejected}
    over = []
    quotes = {}
    for h in task.hotels:
        if getattr(h, "comparison_only", False):
            continue
        if (h.currency != "INR" or not h.booking_total or round(h.booking_total) <= 0
                or "price_requires_member_sign_in" in h.missing_financials):
            continue
        total = math.ceil(max(h.booking_total, getattr(h, "effective_total", None) or 0))
        if req.budget_total is not None and total > req.budget_total:
            if h.id not in excluded or excluded[h.id].startswith("trip total "):
                over.append(total)
            continue
        if h.id in excluded or h.score is None:
            continue
        quotes[h.id] = dict(category="Hotels", name=h.name, trip=req.city, date=f"{start} → {end}",
                            people=req.guests, amount=round(h.booking_total), trip_total=total,
                            budget_total=req.budget_total,
                            basis=f"Booking.com stay for all nights. The group total includes ₹{total - round(h.booking_total):,} "
                                  "in estimated local travel, excluded from the wallet payment. Unlisted fees may apply.")
    top = next((h for h in task.hotels if h.score is not None), None)
    manual = getattr(top, "comparison_only", False)
    if manual and not quotes:
        return {"why": "Comparison rates require manual review on Google Hotels. No payment was made."}
    if not quotes and over:
        return {"why": over_budget(min(over), req.budget_total)}
    if not quotes:
        return {"why": "No eligible stay had a public INR total within your requirements. Check prices, dates and budget."}
    issue(quotes.values())
    ids = {k: v["id"] for k, v in quotes.items()}
    return dict(offers=ids, best_offer=next(iter(ids.values())) if task.auto_book and not manual else None)
