import json
from datetime import date

from tools.order_events.generate import generate_events, to_ndjson

ORDERS = [(i, 1000 + i) for i in range(1, 30)]
DAY = date(2026, 11, 1)
TYPES = {"order_created", "payment_captured", "shipped", "returned"}


def test_deterministic_for_seed():
    assert generate_events(ORDERS, DAY, seed=1) == generate_events(ORDERS, DAY, seed=1)
    assert generate_events(ORDERS, DAY, seed=1) != generate_events(ORDERS, DAY, seed=2)


def test_event_shape_v1():
    e = generate_events(ORDERS, DAY, seed=1)[0]
    assert {"event_id", "event_type", "event_ts", "schema_version", "order_id", "customer_id",
            "amount", "currency", "shipping", "ip_address"} <= set(e)
    assert e["schema_version"] == 1 and e["event_type"] in TYPES
    assert "email" in e["shipping"] and "carrier" not in e["shipping"]
    assert e["event_ts"].startswith("2026-11-01")


def test_schema_v2_adds_carrier_and_drops_nothing():
    v1 = generate_events(ORDERS, DAY, seed=1)[0]
    v2 = generate_events(ORDERS, DAY, seed=1, drift_after=DAY)[0]
    assert v2["schema_version"] == 2 and v2["shipping"]["carrier"]
    assert set(v1) <= set(v2)


def test_some_events_are_messy():
    events = generate_events(ORDERS, DAY, seed=1, n=200)
    assert any("customer_id" not in e for e in events)
    assert any(isinstance(e["amount"], str) for e in events)


def test_ndjson_one_json_per_line():
    events = generate_events(ORDERS, DAY, seed=1, n=10)
    lines = to_ndjson(events).strip().split("\n")
    assert len(lines) == 10 and [json.loads(x) for x in lines] == events


def test_event_ids_unique_unless_duplicates():
    ids = [e["event_id"] for e in generate_events(ORDERS, DAY, seed=1, n=100)]
    assert len(ids) == len(set(ids))
    dup = [e["event_id"] for e in generate_events(ORDERS, DAY, seed=1, n=100, duplicates=True)]
    assert len(dup) > len(set(dup))
