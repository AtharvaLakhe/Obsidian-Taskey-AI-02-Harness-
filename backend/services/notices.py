"""User-facing explanations for search problems.

Formerly part of the simulated wallet, which 1.2.0 removed: Taskey no longer keeps a
balance, issues offers or prints invoices. Booking happens on the provider's site.
"""


def over_budget(total, cap):
    return (f"Lowest group total ₹{total:,.0f} exceeds your ₹{cap:,.0f} limit by ₹{total-cap:,.0f}. "
            "Change the search or raise the limit.")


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
