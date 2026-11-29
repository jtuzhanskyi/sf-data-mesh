import pytest

pytestmark = pytest.mark.smoke

INTEGRATION = "SALES_S3_INT"


def test_integration_exists_and_enabled(sf):
    rows = sf(f"SHOW STORAGE INTEGRATIONS LIKE '{INTEGRATION}'")
    assert len(rows) == 1
    assert rows[0][1] == "EXTERNAL_STAGE"
    assert str(rows[0][3]).lower() == "true"


def test_sales_engineer_can_use_integration(sf):
    rows = sf(f"SHOW GRANTS ON INTEGRATION {INTEGRATION}")
    assert any(r[1] == "USAGE" and r[4] == "ROLE" and r[5] == "SALES_ENGINEER" for r in rows), rows


# ---------------- S4: stage + external table ----------------
import os  # noqa: E402

STAGE = "SALES_DB.RAW.ORDER_EVENTS_STAGE"
EXT = "SALES_DB.RAW.ORDER_EVENTS_EXT"
ENG = "SALES_ENGINEER"


def refresh(sf):
    sf(f"ALTER EXTERNAL TABLE {EXT} REFRESH", role=ENG)


def test_stage_lists_uploaded_files(sf):
    rows = sf(f"LIST @{STAGE}", role=ENG)
    assert len(rows) >= 1 and all(r[0].endswith(".json") or "_SUCCESS" in r[0] for r in rows)


def test_external_table_exposes_variant(sf):
    refresh(sf)
    total, with_id = sf(f"SELECT COUNT(*), COUNT(VALUE:event_id) FROM {EXT}", role=ENG)[0]
    assert total > 0 and total == with_id


def test_event_date_partition_column(sf):
    refresh(sf)
    rows = sf(f"SELECT COUNT(*), COUNT_IF(EVENT_DATE IS NULL), COUNT_IF(EVENT_DATE <> TO_DATE(VALUE:event_ts::STRING)) FROM {EXT}", role=ENG)
    total, null_dates, mismatched = rows[0]
    assert total > 0 and null_dates == 0 and mismatched == 0


def test_stray_files_ignored(sf):
    boto3 = pytest.importorskip("boto3")
    if boto3.Session().get_credentials() is None or not os.environ.get("S3_BUCKET_NAME"):
        pytest.skip("no AWS credentials / S3_BUCKET_NAME")
    s3, bucket = boto3.client("s3"), os.environ["S3_BUCKET_NAME"]
    refresh(sf)
    before = sf(f"SELECT COUNT(*) FROM {EXT}", role=ENG)[0][0]
    keys = ["sales/order_events/dt=2026-11-01/_SUCCESS", "sales/order_events/dt=2026-11-01/notes.tmp"]
    try:
        for k in keys:
            s3.put_object(Bucket=bucket, Key=k, Body=b"not json at all")
        refresh(sf)
        assert sf(f"SELECT COUNT(*) FROM {EXT}", role=ENG)[0][0] == before
    finally:
        for k in keys:
            s3.delete_object(Bucket=bucket, Key=k)
