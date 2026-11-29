#!/usr/bin/env python3
"""Measure Snowpipe auto-ingest latency: seconds from S3 put_object returning to the file's rows being queryable in SHIPMENTS_LANDING.

Env: S3_BUCKET_NAME, AWS_PROFILE, SNOWFLAKE_* (as upload_order_events.py). Each run uploads one fresh file (unique seed).
Compare with ADR 0007 (external table, ~80 s).
"""
import argparse
import os
import random
import statistics
import sys
import time
from datetime import date
from pathlib import Path

import boto3
import snowflake.connector
from cryptography.hazmat.primitives import serialization

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.shipments.generate import generate_shipments, to_ndjson  # noqa: E402


def _connect():
    with open(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], "rb") as f:
        key = serialization.load_pem_private_key(f.read(), password=None)
    der = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return snowflake.connector.connect(
        account=f"{os.environ['SNOWFLAKE_ORGANIZATION_NAME']}-{os.environ['SNOWFLAKE_ACCOUNT_NAME']}",
        user=os.environ.get("SNOWFLAKE_USER", "SVC_DEPLOYER"),
        private_key=der, role="SALES_ENGINEER", warehouse="WH_SALES",
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--runs", type=int, default=5)
    p.add_argument("--n", type=int, default=200)
    p.add_argument("--timeout", type=int, default=300)
    a = p.parse_args()

    s3, bucket, conn = boto3.client("s3"), os.environ["S3_BUCKET_NAME"], _connect()
    cur = conn.cursor()
    orders = [(i, 1000 + i) for i in range(1, 30)]
    day, results = date(2026, 10, 2), []
    for r in range(a.runs):
        seed = random.randrange(10**6, 10**9)
        name = f"shipments-{seed}.json"
        s3.put_object(Bucket=bucket, Key=f"sales/shipments/dt={day.isoformat()}/{name}",
                      Body=to_ndjson(generate_shipments(orders, day, seed, a.n)).encode())
        t0 = time.time()
        while True:
            cur.execute(f"SELECT COUNT(*) FROM SALES_DB.RAW.SHIPMENTS_LANDING WHERE FILE_NAME LIKE '%{name}'")
            if cur.fetchone()[0] >= a.n:
                results.append(time.time() - t0)
                break
            if time.time() - t0 > a.timeout:
                results.append(float("nan"))
                break
            time.sleep(2)
        print(f"run {r + 1}: {results[-1]:.1f} s", flush=True)
    ok = [x for x in results if x == x]
    if ok:
        print(f"median {statistics.median(ok):.1f} s, mean {statistics.mean(ok):.1f} s, min {min(ok):.1f}, max {max(ok):.1f} ({len(ok)}/{a.runs} ok)")
    conn.close()


if __name__ == "__main__":
    main()
