import json
import os
import random
import time

import pytest

pytestmark = pytest.mark.smoke

ENG = "MARKET_INTEL_ENGINEER"
PIPE = "MARKET_INTEL_DB.RAW.NEWS_PIPE"
TABLE = "MARKET_INTEL_DB.RAW.NEWS_ARTICLES"
TIMEOUT_S = 300
QUIET_S = 100


def test_pipe_exists_auto_ingest(sf):
    rows = sf("SHOW PIPES LIKE 'NEWS_PIPE' IN SCHEMA MARKET_INTEL_DB.RAW", role=ENG)
    assert len(rows) == 1
    text = " ".join(str(c) for c in rows[0])
    assert "NEWS_ARTICLES" in text and "arn:aws:sqs" in text
    arn = next(t for t in text.split() if t.startswith("arn:aws:sqs"))
    ship = sf("SHOW PIPES LIKE 'SHIPMENTS_PIPE' IN SCHEMA SALES_DB.RAW", role="SALES_ENGINEER")
    assert arn in " ".join(str(c) for c in ship[0]), "shared-queue assumption (ADR 0008) broken"


def test_stage_lists_without_error(sf):
    sf("LIST @MARKET_INTEL_DB.RAW.NEWS_STAGE", role=ENG)


def test_landing_columns(sf):
    cols = {r[0] for r in sf(f"DESC TABLE {TABLE}", role=ENG)}
    assert {"VALUE", "FILE_NAME", "LOADED_AT"} <= cols


def test_reupload_same_article_is_not_loaded_twice(sf):
    boto3 = pytest.importorskip("boto3")
    bucket = os.environ.get("S3_BUCKET_NAME")
    if boto3.Session().get_credentials() is None or not bucket:
        pytest.skip("no AWS credentials / S3_BUCKET_NAME")
    status = json.loads(sf(f"SELECT SYSTEM$PIPE_STATUS('{PIPE}')", role=ENG)[0][0])
    if status["executionState"] != "RUNNING":
        pytest.skip(f"pipe is paused: ALTER PIPE {PIPE} SET PIPE_EXECUTION_PAUSED = FALSE")
    s3 = boto3.client("s3")
    aid = f"test{random.randrange(10**9)}"
    key = f"market_intel/news/TEST/{aid}.json"
    body = json.dumps({"article_id": aid, "ticker": "TEST", "title": "t", "summary": "s"}).encode()
    count = lambda: sf(f"SELECT COUNT(*) FROM {TABLE} WHERE FILE_NAME LIKE '%{aid}.json'", role=ENG)[0][0]
    try:
        s3.put_object(Bucket=bucket, Key=key, Body=body)
        start = time.time()
        while count() < 1:
            assert time.time() - start < TIMEOUT_S, "not loaded within 300s"
            time.sleep(3)
        s3.put_object(Bucket=bucket, Key=key, Body=body)
        time.sleep(QUIET_S)
        assert count() == 1
    finally:
        s3.delete_object(Bucket=bucket, Key=key)
