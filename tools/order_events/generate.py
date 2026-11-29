"""Synthetic Sales order events (JSON) for the S3 external-table product. Deterministic per seed."""
import json
import random
import uuid
from datetime import date, datetime, timedelta

EVENT_TYPES = ["order_created", "payment_captured", "shipped", "returned"]
CARRIERS = ["DHL", "UPS", "FEDEX", "DPD"]
MESSY_MISSING_CUSTOMER = 7  # every 50th event (offset) lacks customer_id
MESSY_BAD_AMOUNT = 13  # every 50th event (offset) has a non-numeric amount


def generate_events(
    orders: list[tuple[int, int]],
    day: date,
    seed: int,
    n: int = 200,
    *,
    drift_after: date | None = None,
    duplicates: bool = False,
) -> list[dict]:
    """orders: (order_key, customer_key) pairs. From `drift_after` on, events use schema v2 (adds shipping.carrier)."""
    rng = random.Random(seed)
    v2 = drift_after is not None and day >= drift_after
    midnight = datetime(day.year, day.month, day.day)
    events = []
    for i in range(n):
        order_key, customer_key = rng.choice(orders)
        shipping = {"email": f"user{customer_key}@example.com"}
        if v2:
            shipping["carrier"] = rng.choice(CARRIERS)
        e = {
            "event_id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
            "event_type": rng.choice(EVENT_TYPES),
            "event_ts": (midnight + timedelta(seconds=rng.randrange(86400))).isoformat(),
            "schema_version": 2 if v2 else 1,
            "order_id": order_key,
            "customer_id": customer_key,
            "amount": round(rng.uniform(5, 5000), 2),
            "currency": "USD",
            "shipping": shipping,
            "ip_address": ".".join(str(rng.randrange(1, 255)) for _ in range(4)),
        }
        if i % 50 == MESSY_MISSING_CUSTOMER:
            del e["customer_id"]
        if i % 50 == MESSY_BAD_AMOUNT:
            e["amount"] = f"{e['amount']}x"
        events.append(e)
    if duplicates:
        events += [dict(e) for e in events[:3]]
    return events


def to_ndjson(events: list[dict]) -> str:
    return "".join(json.dumps(e, separators=(",", ":")) + "\n" for e in events)
