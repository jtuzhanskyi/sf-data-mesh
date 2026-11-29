import json
from datetime import date

from tools.shipments.generate import generate_shipments, to_ndjson

ORDERS = [(i, 1000 + i) for i in range(1, 30)]
DAY = date(2026, 11, 1)
KEYS = {"event_id", "order_id", "customer_id", "carrier", "status", "shipped_ts", "delivered_ts", "weight_kg"}


def test_deterministic_for_seed():
    assert generate_shipments(ORDERS, DAY, seed=1) == generate_shipments(ORDERS, DAY, seed=1)
    assert generate_shipments(ORDERS, DAY, seed=1) != generate_shipments(ORDERS, DAY, seed=2)


def test_shape():
    for e in generate_shipments(ORDERS, DAY, seed=1, n=100):
        assert (KEYS - {"carrier"}) <= set(e)
        assert e["shipped_ts"].startswith("2026-11-01")
        assert (e["delivered_ts"] is not None) == (e["status"] == "delivered")
        assert e["status"] in {"label_created", "in_transit", "delivered", "exception"}


def test_missing_carrier_every_50th():
    ev = generate_shipments(ORDERS, DAY, seed=1, n=100)
    missing = [i for i, e in enumerate(ev) if "carrier" not in e]
    assert missing == [7, 57]


def test_ndjson_one_line_per_event():
    ev = generate_shipments(ORDERS, DAY, seed=1, n=10)
    lines = to_ndjson(ev).splitlines()
    assert len(lines) == 10 and json.loads(lines[0]) == ev[0]
