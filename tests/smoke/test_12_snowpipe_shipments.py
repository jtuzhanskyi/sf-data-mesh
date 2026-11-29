import json

import pytest

pytestmark = pytest.mark.smoke

ENG = "SALES_ENGINEER"
PIPE = "SALES_DB.RAW.SHIPMENTS_PIPE"
LANDING = "SALES_DB.RAW.SHIPMENTS_LANDING"


def test_pipe_exists_auto_ingest(sf):
    rows = sf("SHOW PIPES LIKE 'SHIPMENTS_PIPE' IN SCHEMA SALES_DB.RAW", role=ENG)
    assert len(rows) == 1
    text = " ".join(str(c) for c in rows[0])
    assert "SHIPMENTS_LANDING" in text and "arn:aws:sqs" in text


def test_pipe_running_or_paused(sf):  # left PAUSED between demos (credit protection), like the tasks
    status = json.loads(sf(f"SELECT SYSTEM$PIPE_STATUS('{PIPE}')", role=ENG)[0][0])
    assert status["executionState"] in {"RUNNING", "PAUSED"}


def test_landing_table_columns(sf):
    cols = {r[0] for r in sf(f"DESC TABLE {LANDING}", role=ENG)}
    assert {"VALUE", "FILE_NAME", "FILE_ROW_NUMBER", "LOADED_AT"} <= cols


# ---------------- behaviour: needs AWS credentials, S3_BUCKET_NAME ----------------
import os  # noqa: E402
import random  # noqa: E402
import time  # noqa: E402
from datetime import date  # noqa: E402

from tools.shipments.generate import generate_shipments, to_ndjson  # noqa: E402

N = 20
TIMEOUT_S = 300
QUIET_S = 100  # long enough for a duplicate / stray notification to have been processed (typical latency is ~1-2 min)


@pytest.fixture
def landed(sf):
    """Upload one file (unique key per test), wait until it is loaded, then re-upload the same file and a stray file."""
    boto3 = pytest.importorskip("boto3")
    bucket = os.environ.get("S3_BUCKET_NAME")
    if boto3.Session().get_credentials() is None or not bucket:
        pytest.skip("no AWS credentials / S3_BUCKET_NAME")
    status = json.loads(sf(f"SELECT SYSTEM$PIPE_STATUS('{PIPE}')", role=ENG)[0][0])
    if status["executionState"] != "RUNNING":
        pytest.skip("pipe is paused: ALTER PIPE SALES_DB.RAW.SHIPMENTS_PIPE SET PIPE_EXECUTION_PAUSED = FALSE")
    s3 = boto3.client("s3")
    seed = random.randrange(10**6, 10**9)
    day = date(2026, 10, 1)
    key = f"sales/shipments/dt={day.isoformat()}/shipments-{seed}.json"
    stray = f"sales/shipments/dt={day.isoformat()}/_SUCCESS-{seed}"
    body = to_ndjson(generate_shipments([(i, 1000 + i) for i in range(1, 30)], day, seed, N)).encode()
    t0 = time.time()
    s3.put_object(Bucket=bucket, Key=key, Body=body)
    return {"s3": s3, "bucket": bucket, "key": key, "stray": stray, "body": body, "t0": t0}


def _count(sf, like: str) -> int:
    return sf(f"SELECT COUNT(*) FROM {LANDING} WHERE FILE_NAME LIKE '%{like}'", role=ENG)[0][0]


def _wait_loaded(sf, like: str, expected: int) -> float:
    start = time.time()
    while time.time() - start < TIMEOUT_S:
        if _count(sf, like) >= expected:
            return time.time() - start
        time.sleep(3)
    raise AssertionError(f"{like}: not loaded within {TIMEOUT_S}s")


def test_file_ingested_within_5_min(sf, landed):
    _wait_loaded(sf, landed["key"].rsplit("/", 1)[1], N)
    total, with_id, with_loaded = sf(
        f"SELECT COUNT(*), COUNT(VALUE:event_id), COUNT(LOADED_AT) FROM {LANDING} WHERE FILE_NAME LIKE '%{landed['key'].rsplit('/', 1)[1]}'",
        role=ENG,
    )[0]
    assert total == with_id == with_loaded == N


def test_missing_field_lands(sf, landed):
    name = landed["key"].rsplit("/", 1)[1]
    _wait_loaded(sf, name, N)
    missing = sf(f"SELECT COUNT(*) FROM {LANDING} WHERE FILE_NAME LIKE '%{name}' AND VALUE:carrier IS NULL", role=ENG)[0][0]
    assert missing == 1  # generator drops carrier on event index 7 only (N < 57)


def test_reupload_and_stray_file_do_not_add_rows(sf, landed):
    name = landed["key"].rsplit("/", 1)[1]
    _wait_loaded(sf, name, N)
    landed["s3"].put_object(Bucket=landed["bucket"], Key=landed["key"], Body=landed["body"])  # same key, same content
    landed["s3"].put_object(Bucket=landed["bucket"], Key=landed["stray"], Body=b"not json at all")
    time.sleep(QUIET_S)
    assert _count(sf, name) == N, "re-uploaded identical file was loaded twice"
    assert _count(sf, landed["stray"].rsplit("/", 1)[1]) == 0, "stray file was loaded"
    status = json.loads(sf(f"SELECT SYSTEM$PIPE_STATUS('{PIPE}')", role=ENG)[0][0])
    assert status["executionState"] in {"RUNNING", "PAUSED"}
