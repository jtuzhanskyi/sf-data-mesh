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


# ---------------- S6: SALES_ORDER_EVENTS product ----------------
import re  # noqa: E402
from pathlib import Path  # noqa: E402

import snowflake.connector.errors as sfe  # noqa: E402
import yaml  # noqa: E402

VIEW = "SALES_DB.PRODUCT.SALES_ORDER_EVENTS"
CONTRACT = yaml.safe_load((Path(__file__).resolve().parents[2] / "contracts/sales/sales_order_events.yaml").read_text())


def test_product_view_typed_columns(sf):
    rows = sf(
        "SELECT COLUMN_NAME, DATA_TYPE FROM SALES_DB.INFORMATION_SCHEMA.COLUMNS "
        "WHERE TABLE_SCHEMA = 'PRODUCT' AND TABLE_NAME = 'SALES_ORDER_EVENTS' ORDER BY ORDINAL_POSITION",
        role=ENG,
    )
    assert rows == [(c["name"], c["type"]) for c in CONTRACT["columns"]]


def test_view_dedups_events(sf):
    refresh(sf)
    raw_rows, raw_distinct = sf(f"SELECT COUNT(*), COUNT(DISTINCT VALUE:event_id::STRING) FROM {EXT}", role=ENG)[0]
    assert raw_rows > raw_distinct, "fixture needs duplicate deliveries in S3 (scripts/upload_order_events.py --duplicates / --suffix)"
    rows, distinct = sf(f"SELECT COUNT(*), COUNT(DISTINCT EVENT_ID) FROM {VIEW}", role=ENG)[0]
    assert rows == distinct == raw_distinct


def test_drift_nulls_not_errors(sf):
    refresh(sf)
    rows = dict((v, (n, with_carrier)) for v, n, with_carrier in sf(
        f"SELECT SCHEMA_VERSION, COUNT(*), COUNT(CARRIER) FROM {VIEW} GROUP BY 1", role=ENG))
    assert set(rows) == {1, 2}, rows
    assert rows[1][1] == 0 and rows[2][1] == rows[2][0]


def test_messy_values_become_null(sf):
    refresh(sf)
    bad_amount, no_customer = sf(
        f"SELECT COUNT_IF(AMOUNT IS NULL), COUNT_IF(CUSTOMER_KEY IS NULL) FROM {VIEW}", role=ENG)[0]
    assert bad_amount >= 1 and no_customer >= 1


def test_pii_masked_for_marketing(sf):
    refresh(sf)
    q = f"SELECT SHIPPING_EMAIL, IP_ADDRESS FROM {VIEW} WHERE SHIPPING_EMAIL IS NOT NULL ORDER BY EVENT_ID LIMIT 20"
    clear = sf(q, role=ENG)
    masked = sf(q, role="MARKETING_ENGINEER")
    assert clear and all(e.endswith("@example.com") for e, _ in clear)
    assert masked and all(not e.endswith("@example.com") and ip != cip for (e, ip), (_, cip) in zip(masked, clear))


def test_pii_tag_coverage(sf):
    """ADR 0003 compensating control: every PII-tagged view column is wrapped in MASK_PII_STRING(<col>, 'SALES')."""
    rows = sf(
        f"SELECT COLUMN_NAME FROM TABLE(SALES_DB.INFORMATION_SCHEMA.TAG_REFERENCES_ALL_COLUMNS('{VIEW}', 'table')) "
        "WHERE TAG_NAME = 'PII' AND TAG_VALUE <> 'NONE'",
        role=ENG,
    )
    tagged = {r[0] for r in rows}
    assert tagged == {c["name"] for c in CONTRACT["columns"] if c["pii"] != "NONE"} == {"SHIPPING_EMAIL", "IP_ADDRESS"}
    ddl = sf(f"SELECT GET_DDL('VIEW', '{VIEW}')", role=ENG)[0][0]
    for col in tagged:
        assert re.search(rf"MASK_PII_STRING\([^;]*?\b{col}\b[^;]*?,\s*'SALES'\s*\)", ddl, re.I | re.S), col


@pytest.mark.parametrize("sql", [f"SELECT 1 FROM {EXT} LIMIT 1", f"LIST @{STAGE}", "SELECT 1 FROM SALES_DB.RAW.ORDER_EVENTS_EXT"])
def test_consumers_cannot_read_raw_or_stage(sf, sql):
    with pytest.raises(sfe.ProgrammingError):
        sf(sql, role="MARKETING_ENGINEER")


def test_product_tags_match_contract(sf):
    for tag, expected in (("PRODUCT_TIER", CONTRACT["tier"]), ("DOMAIN", CONTRACT["domain"]), ("DATA_OWNER", CONTRACT["owner"])):
        got = sf(f"SELECT SYSTEM$GET_TAG('PLATFORM_DB.GOVERNANCE.{tag}', '{VIEW}', 'table')", role=ENG)[0][0]
        assert got == expected, tag


# ---------------- S7: Marketing consumes the product ----------------
MKT = "MARKETING_ENGINEER"
BY_NATION = "MARKETING_DB.REPORTING.ORDER_EVENTS_BY_NATION"


def test_events_by_nation_is_region_filtered(sf):
    refresh(sf)
    rows = sf(f"SELECT NATION_NAME, REGION_NAME, EVENT_TYPE, EVENT_COUNT, TOTAL_AMOUNT FROM {BY_NATION}", role=MKT)
    assert rows
    assert {r[1] for r in rows} <= {"EUROPE", "AMERICA"}
    assert {r[2] for r in rows} <= {"order_created", "payment_captured", "shipped", "returned"}
    assert all(r[3] > 0 for r in rows)


def test_events_without_customer_are_excluded(sf):
    refresh(sf)
    shown = sf(f"SELECT SUM(EVENT_COUNT) FROM {BY_NATION}", role=MKT)[0][0]
    with_customer = sf(f"SELECT COUNT(*) FROM {VIEW} WHERE CUSTOMER_KEY IS NOT NULL", role=MKT)[0][0]
    assert 0 < shown <= with_customer


# ---------------- final-review fixes ----------------
def test_bucket_notification_covers_creates_and_removals():
    """Deleted files must leave the external table's file list too, or queries fail on missing remote files."""
    boto3 = pytest.importorskip("boto3")
    if boto3.Session().get_credentials() is None or not os.environ.get("S3_BUCKET_NAME"):
        pytest.skip("no AWS credentials / S3_BUCKET_NAME")
    cfg = boto3.client("s3").get_bucket_notification_configuration(Bucket=os.environ["S3_BUCKET_NAME"])
    events = {e for q in cfg.get("QueueConfigurations", []) for e in q["Events"]}
    assert {"s3:ObjectCreated:*", "s3:ObjectRemoved:*"} <= events, events
