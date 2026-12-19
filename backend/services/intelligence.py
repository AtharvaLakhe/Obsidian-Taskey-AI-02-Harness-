"""Deterministic finance, geography and ranking.

Nothing in this module calls an LLM. A 4B model must never compute a total the user
will act on, and spec section 6 forbids inventing charges or assuming unknown ones
are zero. Every number here traces to extracted data or a labelled estimate.
"""
from __future__ import annotations

import math
from typing import Iterable

from schemas.models import Charge, Hotel, Requirements

# Straight-line transport cost model. These are labelled estimates everywhere they
# surface in the UI - they are not extracted data and must never be presented as such.
TRANSPORT_COST_PER_KM_INR = 95.0   # London taxi/transit blended, per km, per journey
JOURNEYS_PER_DAY = 2               # out and back
TRANSPORT_MINUTES_PER_KM = 3.2     # urban average including waiting

EARTH_RADIUS_KM = 6371.0
AIRPORT_RADIUS_KM = 5

DEFAULT_WEIGHTS = {
    "cost": 0.30,
    "rating": 0.25,
    "location": 0.20,
    "amenities": 0.10,
    "cancellation": 0.10,
    "provider": 0.05,
}

OPTIMIZATION_PRESETS: dict[str, dict[str, float]] = {
    "balanced": DEFAULT_WEIGHTS,
    "cheapest": {"cost": 0.65, "rating": 0.12, "location": 0.10, "amenities": 0.05, "cancellation": 0.05, "provider": 0.03},
    "highest_rated": {"cost": 0.12, "rating": 0.58, "location": 0.15, "amenities": 0.07, "cancellation": 0.05, "provider": 0.03},
    "best_location": {"cost": 0.15, "rating": 0.15, "location": 0.55, "amenities": 0.07, "cancellation": 0.05, "provider": 0.03},
    "most_flexible": {"cost": 0.20, "rating": 0.15, "location": 0.15, "amenities": 0.05, "cancellation": 0.42, "provider": 0.03},
}

PROVIDER_RELIABILITY = {"Booking.com": 0.95, "Hotels.com": 0.88}


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


# --------------------------------------------------------------------------
# Agent 03 - Financial intelligence
# --------------------------------------------------------------------------

def compute_finances(hotel: Hotel, req: Requirements) -> Hotel:
    """Booking Total = Base + Confirmed Mandatory Charges.
    Effective Trip Cost = Booking Total + Estimated Transport + Relevant Extras.

    Conditional and estimated charges are kept out of Booking Total by design.
    """
    if hotel.base_price is None:
        hotel.booking_total = None
        hotel.effective_total = None
        if "price_not_found" not in hotel.missing_financials:
            hotel.missing_financials.append("price_not_found")
        return hotel

    confirmed = sum(c.amount for c in hotel.charges if c.confidence == "confirmed")
    hotel.booking_total = round(hotel.base_price + confirmed, 2)

    nights = req.nights or 1
    # Airport transfers happen on arrival and departure, not twice each night.
    airport_km = hotel.distance_km.get("airport")
    places = [v for k, v in hotel.distance_km.items() if k not in {"city_centre", "airport"}]
    daily = sum(places) / len(places) if places else (
        None if req.near_airport else hotel.distance_km.get("city_centre"))
    if airport_km is not None or daily is not None:
        total_km = (daily or 0) * JOURNEYS_PER_DAY * nights + 2 * (airport_km or 0)
        hotel.transport_estimate = round(total_km * TRANSPORT_COST_PER_KM_INR, 2)
        hotel.daily_travel_minutes = round(total_km * TRANSPORT_MINUTES_PER_KM / nights, 1)
        hotel.charges.append(
            Charge(
                label="Estimated local transport",
                amount=hotel.transport_estimate,
                confidence="estimated",
                source=f"{total_km:.1f} km total, straight-line estimate",
            )
        )
    else:
        hotel.transport_estimate = None
        hotel.missing_financials.append("distance_unknown_transport_not_estimated")

    hotel.effective_total = round(hotel.booking_total + (hotel.transport_estimate or 0.0), 2)
    return hotel


# --------------------------------------------------------------------------
# Agent 04 - Geography
# --------------------------------------------------------------------------

def attach_attraction_distances(
    hotel: Hotel, attractions: dict[str, tuple[float, float]]
) -> Hotel:
    """Straight-line distance to each named attraction. Explicitly an estimate."""
    if hotel.lat is None or hotel.lon is None:
        return hotel
    for name, coords in attractions.items():
        hotel.distance_km[name] = round(haversine_km((hotel.lat, hotel.lon), coords), 2)
    return hotel


def optimize_route(
    start: tuple[float, float], stops: dict[str, tuple[float, float]]
) -> list[str]:
    """Nearest-neighbour visiting order from the hotel."""
    remaining = dict(stops)
    order: list[str] = []
    current = start
    while remaining:
        nxt = min(remaining, key=lambda k: haversine_km(current, remaining[k]))
        order.append(nxt)
        current = remaining.pop(nxt)
    return order


# --------------------------------------------------------------------------
# Agent 05 - Decision and review
# --------------------------------------------------------------------------

def apply_hard_constraints(hotels: Iterable[Hotel], req: Requirements) -> tuple[list[Hotel], list[tuple[Hotel, str]]]:
    """Hard constraints run before scoring, per spec section 6. Returns (eligible, rejected)."""
    eligible: list[Hotel] = []
    rejected: list[tuple[Hotel, str]] = []
    for h in hotels:
        h.score = None
        h.score_breakdown = {}
        if h.effective_total is None:
            rejected.append((h, "no usable price"))
            continue
        if "price_requires_member_sign_in" in h.missing_financials:
            rejected.append((h, "sign-in required for this rate"))
            continue
        if req.min_stars and (h.stars or 0) < req.min_stars:
            rejected.append((h, f"{h.stars}-star property" if h.stars else "hotel class not listed"))
            continue
        if req.near_airport:
            distance = h.distance_km.get("airport")
            if distance is None or distance > AIRPORT_RADIUS_KM:
                rejected.append((h, "airport distance unavailable" if distance is None
                                 else f"{distance:g} km from the airport"))
                continue
        if req.min_rating and (h.rating or 0) < req.min_rating:
            rejected.append((h, f"rating {h.rating} below minimum {req.min_rating}"))
            continue
        if req.breakfast_required and not h.breakfast_included:
            rejected.append((h, "breakfast not included"))
            continue
        if req.free_cancellation_required and not h.free_cancellation:
            rejected.append((h, "no free cancellation"))
            continue
        if req.budget_total and h.effective_total > req.budget_total:
            rejected.append((h, f"trip total ₹{h.effective_total:,.0f} over budget ₹{req.budget_total:,.0f}"))
            continue
        eligible.append(h)
    return eligible, rejected


def group_rates(eligible: list[Hotel], req: Requirements) -> list[Hotel]:
    """Group matching names only after checking each listing independently.

    Keep room terms, fees and checkout attached to the direct listing. A cheaper
    comparison price is not necessarily for the same room or refund policy.
    """
    def key(h):
        return " ".join(h.name.casefold().split())

    direct = {key(h): h for h in eligible if not h.comparison_only}
    grouped = []
    for h in eligible:
        if not h.comparison_only:
            grouped.append(h)
            continue
        target = direct.get(key(h), h)
        target.site_rates = [
            r for r in h.site_rates
            if not req.budget_total or r.total + (target.transport_estimate or 0) <= req.budget_total
        ]
        if target.site_rates:
            target.comparison_url = h.comparison_url
        if target is h:
            grouped.append(h)
    return grouped


def _normalize(values: list[float | None], invert: bool = False) -> list[float]:
    """Min-max to 0..1. Missing values score 0 - never a flattering default."""
    present = [v for v in values if v is not None]
    if not present:
        return [0.0] * len(values)
    lo, hi = min(present), max(present)
    out: list[float] = []
    for v in values:
        if v is None:
            out.append(0.0)
        elif hi == lo:
            out.append(1.0)
        else:
            n = (v - lo) / (hi - lo)
            out.append(1.0 - n if invert else n)
    return out


def rank(
    hotels: list[Hotel],
    weights: dict[str, float] | None = None,
    req: Requirements | None = None,
) -> list[Hotel]:
    """Score and sort. All metrics normalised across the actual candidate set.

    Soft preferences from `req` bias the amenities component; they never filter.
    """
    if not hotels:
        return []
    w = weights or DEFAULT_WEIGHTS
    quality_first = req and req.budget_total and w == DEFAULT_WEIGHTS
    if quality_first:
        # Once the cap is enforced, favor quality over the cheapest surviving rate.
        w = {**w, "cost": 0.10, "rating": 0.45}

    cost = _normalize([h.effective_total for h in hotels], invert=True)
    rating = _normalize([h.rating for h in hotels])
    # Review volume lends confidence to a rating; log-scaled so 20k reviews does not
    # dwarf 2k outright.
    confidence = _normalize([math.log10(h.review_count) if h.review_count else None for h in hotels])
    target = "airport" if req and req.near_airport else "city_centre"
    location = _normalize([h.distance_km.get(target) for h in hotels], invert=True)
    # Amenity score folds in whichever soft preferences the user expressed.
    def amenity_points(h: Hotel) -> float:
        pts = float(len(h.amenities))
        if req is not None:
            if req.breakfast_preferred and h.breakfast_included:
                pts += 3.0
            if req.free_cancellation_preferred and h.free_cancellation:
                pts += 3.0
            if req.near_transport and any("metro" in a.lower() or "transport" in a.lower()
                                          for a in h.amenities):
                pts += 2.0
        return pts

    amenities = _normalize([amenity_points(h) for h in hotels])
    cancellation = [1.0 if h.free_cancellation else 0.0 for h in hotels]
    # A comparison quote has the same evidence regardless of the named site.
    provider = [0.5 if h.comparison_only else PROVIDER_RELIABILITY.get(h.provider, 0.5) for h in hotels]

    for i, h in enumerate(hotels):
        rating_component = 0.8 * rating[i] + 0.2 * confidence[i]
        if quality_first:
            rating_component = 0.8 * rating_component + 0.2 * (h.stars or 0) / 5
        breakdown = {
            "cost": round(cost[i], 3),
            "rating": round(rating_component, 3),
            "location": round(location[i], 3),
            "amenities": round(amenities[i], 3),
            "cancellation": round(cancellation[i], 3),
            "provider": round(provider[i], 3),
        }
        h.score_breakdown = breakdown
        h.score = round(sum(breakdown[k] * w[k] for k in w), 4)

    return sorted(hotels, key=lambda h: h.score or 0, reverse=True)


def pick_three(hotels: list[Hotel], req: Requirements | None = None) -> dict[str, Hotel | None]:
    """Consume the selected ranking without recomputing it or repeating a property."""
    remaining = []
    seen_ids, seen_names = set(), set()
    for h in hotels:
        name = " ".join(h.name.casefold().split())
        if h.id not in seen_ids and name not in seen_names:
            remaining.append(h)
            seen_ids.add(h.id)
            seen_names.add(name)
    overall = remaining.pop(0) if remaining else None
    value = min(remaining, key=lambda h: (h.effective_total or float("inf")) / (h.rating or 0.1),
                default=None)
    if value:
        remaining.remove(value)
    target = "airport" if req and req.near_airport else "city_centre"
    location = min(remaining, key=lambda h: h.distance_km.get(target, float("inf")), default=None)
    return {"best_overall": overall, "best_value": value, "best_location": location}


def explain(pick: Hotel, alternatives: list[Hotel]) -> list[str]:
    """Evidence-based reasoning. Every claim cites a number we actually hold."""
    lines: list[str] = []
    others = [h for h in alternatives if h.id != pick.id and h.effective_total]
    if not others:
        return lines

    cheapest = min(others, key=lambda h: h.effective_total or 0)
    if pick.booking_total and cheapest.booking_total:
        delta = pick.booking_total - cheapest.booking_total
        if delta > 0 and pick.transport_estimate is not None and cheapest.transport_estimate is not None:
            saved = cheapest.transport_estimate - pick.transport_estimate
            # Frame the trade-off truthfully. "More expensive, but..." is only honest
            # when the saving actually covers the premium.
            if saved >= delta:
                lines.append(
                    f"Costs Rs.{delta:,.0f} more to book than the cheapest listing, but its "
                    f"location cuts estimated transport by Rs.{saved:,.0f} - cheaper overall."
                )
            elif saved > 0:
                lines.append(
                    f"Costs Rs.{delta:,.0f} more to book than the cheapest listing. Its location "
                    f"offsets Rs.{saved:,.0f} of that in estimated transport, so the net premium "
                    f"is Rs.{delta - saved:,.0f} - chosen for rating and location, not price."
                )
            else:
                lines.append(
                    f"Costs Rs.{delta:,.0f} more than the cheapest listing - chosen on rating "
                    f"and location rather than price."
                )
        elif delta < 0:
            lines.append(f"Rs.{abs(delta):,.0f} cheaper than the next comparable option.")

    if pick.daily_travel_minutes is not None:
        slowest = max((h.daily_travel_minutes or 0) for h in others)
        if slowest > pick.daily_travel_minutes:
            lines.append(
                f"About {slowest - pick.daily_travel_minutes:.0f} fewer minutes of estimated "
                f"daily travel than the furthest candidate."
            )

    if pick.rating and pick.review_count:
        lines.append(f"Rated {pick.rating}/5 across {pick.review_count:,} guest reviews.")
    if pick.free_cancellation:
        lines.append("Free cancellation, so the booking stays reversible.")
    if any(c.confidence == "confirmed" and c.label == "Taxes and charges" for c in pick.charges):
        lines.append("Provider states taxes and charges are already included in this price.")
    if pick.missing_financials:
        lines.append(
            "Caveat: " + ", ".join(m.replace("_", " ") for m in pick.missing_financials) + "."
        )
    return lines
