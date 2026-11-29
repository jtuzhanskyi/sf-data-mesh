"""Synthetic Sales shipment events (JSON) for the Snowpipe mechanics test. Deterministic per seed."""
import random
import uuid
from datetime import date, datetime, timedelta

from tools.order_events.generate import to_ndjson  # noqa: F401  (re-exported)

CARRIERS = ["DHL", "UPS", "FEDEX", "DPD"]
STATUSES = ["label_created", "in_transit", "delivered", "exception"]
MISSING_CARRIER = 7  # every 50th event (offset) lacks carrier


def generate_shipments(orders: list[tuple[int, int]], day: date, seed: int, n: int = 100) -> list[dict]:
    """orders: (order_key, customer_key) pairs."""
    rng = random.Random(seed)
    midnight = datetime(day.year, day.month, day.day)
    events = []
    for i in range(n):
        order_key, customer_key = rng.choice(orders)
        shipped = midnight + timedelta(seconds=rng.randrange(43200))
        status = rng.choice(STATUSES)
        e = {
            "event_id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
            "order_id": order_key,
            "customer_id": customer_key,
            "carrier": rng.choice(CARRIERS),
            "status": status,
            "shipped_ts": shipped.isoformat(),
            "delivered_ts": (shipped + timedelta(hours=rng.randrange(12, 96))).isoformat() if status == "delivered" else None,
            "weight_kg": round(rng.uniform(0.1, 40), 2),
        }
        if i % 50 == MISSING_CARRIER:
            del e["carrier"]
        events.append(e)
    return events
