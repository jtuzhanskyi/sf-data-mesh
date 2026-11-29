#!/usr/bin/env python3
"""Generate synthetic shipment events for one day and upload them to S3 (sales/shipments/, ingested by SHIPMENTS_PIPE).

Env: same as upload_order_events.py (S3_BUCKET_NAME, AWS_PROFILE, SNOWFLAKE_*).
Same --seed with a different --suffix re-delivers identical content under another key.
"""
import argparse
import os
import sys
from datetime import date
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from tools.shipments.generate import generate_shipments, to_ndjson  # noqa: E402
from upload_order_events import _orders  # noqa: E402


def upload(day: date, seed: int, n: int, suffix: str = "", orders=None) -> str:
    events = generate_shipments(orders or _orders(), day, seed, n)
    key = f"sales/shipments/dt={day.isoformat()}/shipments-{seed}{suffix}.json"
    boto3.client("s3").put_object(Bucket=os.environ["S3_BUCKET_NAME"], Key=key, Body=to_ndjson(events).encode())
    return key


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--day", required=True, type=date.fromisoformat)
    p.add_argument("--n", type=int, default=100)
    p.add_argument("--seed", type=int, help="default: day ordinal")
    p.add_argument("--suffix", default="")
    a = p.parse_args()
    seed = a.seed if a.seed is not None else a.day.toordinal()
    print(f"uploaded {a.n} shipments -> s3://<bucket>/{upload(a.day, seed, a.n, a.suffix)}")


if __name__ == "__main__":
    main()
