import json
import re

import pytest

pytestmark = pytest.mark.smoke

DB = "CUSTOMER_DB"
VIEW = f"{DB}.PRODUCT.CUSTOMER_PROFILE"
MASK = "***MASKED***"


def _scalar(sf, sql, role="CUSTOMER_ENGINEER"):
    return sf(sql, role=role)[0][0]


def test_customer_engineer_sees_unmasked_all_regions(sf):
    phones = [r[0] for r in sf(f"SELECT PHONE FROM {VIEW} LIMIT 50", role="CUSTOMER_ENGINEER")]
    assert phones and all(p != MASK for p in phones)
    assert _scalar(sf, f"SELECT COUNT(DISTINCT REGION_NAME) FROM {VIEW}") == 5


def test_marketing_sees_masked_and_only_allowed_regions(sf):
    rows = sf(f"SELECT PHONE, ADDRESS, CUSTOMER_NAME, REGION_NAME FROM {VIEW}", role="MARKETING_ENGINEER")
    assert rows
    assert all(r[0] == MASK and r[1] == MASK and r[2] == MASK for r in rows)
    assert {r[3] for r in rows} == {"EUROPE", "AMERICA"}


def test_simulate_changes_then_merge_keeps_mart_size(sf):
    before = _scalar(sf, f"SELECT COUNT(*) FROM {DB}.CURATED.MART_CUSTOMER_PROFILE")
    assert before == 150000
    res = json.loads(_scalar(sf, f"CALL {DB}.RAW.SP_SIMULATE_CUSTOMER_CHANGES(50)"))
    assert res["rows"] == 50
    assert _scalar(sf, f"SELECT SYSTEM$STREAM_HAS_DATA('{DB}.RAW.CUSTOMER_STREAM')") is True
    json.loads(_scalar(sf, f"CALL {DB}.CURATED.SP_MERGE_CUSTOMER()"))
    assert _scalar(sf, f"SELECT SYSTEM$STREAM_HAS_DATA('{DB}.RAW.CUSTOMER_STREAM')") is False
    assert _scalar(sf, f"SELECT COUNT(*) FROM {DB}.CURATED.MART_CUSTOMER_PROFILE") == before


def test_stream_task_suspended_with_condition(sf):
    rows = sf(f"SHOW TASKS LIKE 'T_MERGE_CUSTOMER' IN SCHEMA {DB}.CURATED", role="CUSTOMER_ENGINEER")
    assert len(rows) == 1
    # columns: ..., warehouse(7), schedule(8), predecessors(9), state(10), definition(11), condition(12)
    assert rows[0][10] == "suspended"
    assert "STREAM_HAS_DATA" in rows[0][12].upper()


def test_table_tags(sf):
    gov = "PLATFORM_DB.GOVERNANCE"
    tbl = f"{DB}.CURATED.MART_CUSTOMER_PROFILE"
    get = lambda tag, obj, dom: _scalar(sf, f"SELECT SYSTEM$GET_TAG('{gov}.{tag}', '{obj}', '{dom}')")
    assert get("DOMAIN", tbl, "TABLE") == "CUSTOMER"
    assert get("DATA_OWNER", tbl, "TABLE") == "customer-team"
    assert get("PRODUCT_TIER", tbl, "TABLE") == "SILVER"
    assert get("PII", f"{tbl}.PHONE", "COLUMN") == "CONTACT"
    assert get("PII", f"{tbl}.ADDRESS", "COLUMN") == "CONTACT"
    assert get("PII", f"{tbl}.CUSTOMER_NAME", "COLUMN") == "IDENTIFIER"


def test_pii_tag_coverage(sf):
    """Compensating control (ADR 0003): every PII-tagged mart column is masked in the PRODUCT view."""
    rows = sf(
        f"SELECT COLUMN_NAME, TAG_VALUE FROM TABLE({DB}.INFORMATION_SCHEMA.TAG_REFERENCES_ALL_COLUMNS("
        f"'{DB}.CURATED.MART_CUSTOMER_PROFILE', 'table')) WHERE TAG_NAME = 'PII' AND TAG_VALUE <> 'NONE'",
        role="CUSTOMER_ENGINEER",
    )
    tagged = {r[0] for r in rows}
    assert {"PHONE", "ADDRESS", "CUSTOMER_NAME"} <= tagged
    ddl = _scalar(sf, f"SELECT GET_DDL('VIEW','{VIEW}')")
    for col in tagged:
        assert re.search(rf"MASK_PII_STRING\(\s*{col}\s*,\s*'CUSTOMER'\s*\)", ddl, re.I), col
    assert "REGION_ALLOWED" in ddl.upper()
