#!/usr/bin/env python3
"""Fetch latest Google News RSS items per company and upload one JSON object per article to S3 (market_intel/news/).

Env: S3_BUCKET_NAME, AWS_PROFILE (not needed with --dry-run). Keys are link-hash based, so reruns overwrite, not duplicate -
but only within Snowpipe's 14-day load history: each upload has a new body (fetched_at), so an article re-fetched >14 days
after its first load can add a second RAW row (second LLM call, DUPLICATE_COUNT breach, duplicate alerts); feed is when:30d.
Exit 1 only if every ticker failed.
"""
import argparse
import json
import os
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.market_intel.news import COMPANIES, collect, fetch_feed, s3_key  # noqa: E402


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--per-company", type=int, default=10)
    p.add_argument("--dry-run", action="store_true", help="fetch and print, do not upload")
    p.add_argument("--ticker", nargs="+", choices=sorted(COMPANIES), default=sorted(COMPANIES))
    a = p.parse_args()

    records, errors = collect(a.ticker, fetch_feed, a.per_company, datetime.now(timezone.utc))
    for t, err in errors.items():
        print(f"FAILED {t}: {err}", file=sys.stderr)

    if not a.dry_run and records:
        import boto3

        s3, bucket = boto3.client("s3"), os.environ["S3_BUCKET_NAME"]
        for r in records:
            s3.put_object(Bucket=bucket, Key=s3_key(r), Body=json.dumps(r).encode(), ContentType="application/json")

    counts = Counter(r["ticker"] for r in records)
    verb = "fetched (dry-run)" if a.dry_run else "uploaded"
    for t in a.ticker:
        print(f"{t}: {verb} {counts.get(t, 0)}")
    if a.dry_run:
        for r in records[:3]:
            print(json.dumps(r)[:300])
    if len(errors) == len(a.ticker):
        sys.exit(1)


if __name__ == "__main__":
    main()
