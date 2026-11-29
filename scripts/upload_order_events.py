#!/usr/bin/env python3
"""Generate synthetic order events for one day and upload them to S3 as NDJSON.

Env: S3_BUCKET_NAME, AWS_PROFILE (sf-mesh), SNOWFLAKE_ORGANIZATION_NAME/ACCOUNT_NAME/USER/PRIVATE_KEY_PATH.
Order keys come from SALES_DB.RAW.ORDERS so events join to real orders.
Same --seed with a different --suffix re-delivers the same event_ids in a second file (duplicate-delivery demo).
"""
import argparse
import os
import sys
from datetime import date
from pathlib import Path

import boto3
import snowflake.connector
from cryptography.hazmat.primitives import serialization

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.order_events.generate import generate_events, to_ndjson  # noqa: E402


def _orders(limit: int = 500) -> list[tuple[int, int]]:
    with open(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], "rb") as f:
        key = serialization.load_pem_private_key(f.read(), password=None)
    der = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    conn = snowflake.connector.connect(
        account=f"{os.environ['SNOWFLAKE_ORGANIZATION_NAME']}-{os.environ['SNOWFLAKE_ACCOUNT_NAME']}",
        user=os.environ.get("SNOWFLAKE_USER", "SVC_DEPLOYER"),
        private_key=der, role="SALES_ENGINEER", warehouse="WH_SALES",
    )
    try:
        cur = conn.cursor()
        cur.execute(f"SELECT O_ORDERKEY, O_CUSTKEY FROM SALES_DB.RAW.ORDERS LIMIT {limit}")
        return [(int(a), int(b)) for a, b in cur.fetchall()]
    finally:
        conn.close()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--day", required=True, type=date.fromisoformat)
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--seed", type=int, help="default: day ordinal")
    p.add_argument("--drift-after", type=date.fromisoformat, help="from this day on, events use schema v2")
    p.add_argument("--duplicates", action="store_true", help="repeat a few events inside the file")
    p.add_argument("--suffix", default="", help="file name suffix, to re-deliver the same events as another file")
    a = p.parse_args()

    seed = a.seed if a.seed is not None else a.day.toordinal()
    events = generate_events(_orders(), a.day, seed, a.n, drift_after=a.drift_after, duplicates=a.duplicates)
    key = f"sales/order_events/dt={a.day.isoformat()}/events-{seed}{a.suffix}.json"
    boto3.client("s3").put_object(Bucket=os.environ["S3_BUCKET_NAME"], Key=key, Body=to_ndjson(events).encode())
    print(f"uploaded {len(events)} events -> s3://<bucket>/{key}")


if __name__ == "__main__":
    main()
