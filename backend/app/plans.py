"""Plan labels and feature gates. No payment is taken in this build.

PAYMENTS_ENABLED stays off until a provider is wired in test mode. Choosing a
paid plan records the choice and leaves billing to the owner.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")

# Flip to "1" only after a payment provider is configured. This build never charges.
PAYMENTS_ENABLED = False

PLANS = {
    "trial": {
        "id": "trial",
        "name": "Trial",
        "price": "Free for 14 days",
        "features": ("billing", "catalogue", "history", "reports", "whatsapp", "layouts", "talk"),
    },
    "free": {
        "id": "free",
        "name": "Free",
        "price": "₹0",
        "features": ("billing", "catalogue", "history"),
    },
    "shop": {
        "id": "shop",
        "name": "Shop",
        "price": "₹499 / month",
        "features": ("billing", "catalogue", "history", "reports", "whatsapp", "layouts"),
    },
    "counter": {
        "id": "counter",
        "name": "Counter",
        "price": "₹999 / month",
        "features": ("billing", "catalogue", "history", "reports", "whatsapp", "layouts", "talk"),
    },
}

PAID = {"shop", "counter"}
TRIAL_DAYS = 14


def normalize_plan(value: str | None) -> str:
    plan = (value or "").strip().lower()
    return plan if plan in PLANS else ""


def trial_end(now: datetime | None = None) -> str:
    start = now or datetime.now(IST)
    return (start + timedelta(days=TRIAL_DAYS)).isoformat(timespec="seconds")


def effective_plan(plan: str | None, trial_ends_at: str | None, now: datetime | None = None) -> str:
    """Trial stays open until its end. An empty plan is treated as a trial that has not started."""
    chosen = normalize_plan(plan) or "trial"
    if chosen != "trial":
        return chosen
    ends = (trial_ends_at or "").strip()
    if not ends:
        return "trial"
    current = now or datetime.now(IST)
    try:
        deadline = datetime.fromisoformat(ends)
    except ValueError:
        return "trial"
    if deadline.tzinfo is None:
        deadline = deadline.replace(tzinfo=IST)
    return "trial" if current <= deadline else "free"


def allows(plan: str, feature: str) -> bool:
    spec = PLANS.get(plan) or PLANS["free"]
    return feature in spec["features"]


def public_plans() -> list[dict]:
    return [
        {
            "id": spec["id"],
            "name": spec["name"],
            "price": spec["price"],
            "features": list(spec["features"]),
        }
        for spec in (PLANS["free"], PLANS["shop"], PLANS["counter"])
    ]
