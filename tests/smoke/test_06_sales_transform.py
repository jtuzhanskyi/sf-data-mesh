import json

import pytest

pytestmark = pytest.mark.smoke

ROLE = "SALES_ENGINEER"
DB = "SALES_DB"


def _q(sf, sql):
    return sf(sql, role=ROLE)


def _scalar(sf, sql):
    return _q(sf, sql)[0][0]


def test_pipeline_end_to_end(sf):
    _q(sf, f"CALL {DB}.RAW.SP_LOAD_NEXT_BATCH(30)")
    assert _scalar(sf, f"SELECT SYSTEM$STREAM_HAS_DATA('{DB}.RAW.ORDERS_STREAM')") is True
    merged = json.loads(_scalar(sf, f"CALL {DB}.CURATED.SP_MERGE_CURATED()"))
    assert merged["orders"] > 0
    built = json.loads(_scalar(sf, f"CALL {DB}.CURATED.SP_BUILD_MART()"))
    assert built["rows"] > 0

    assert _scalar(sf, f"SELECT COUNT(*) - COUNT(DISTINCT ORDER_KEY) FROM {DB}.CURATED.ORDERS") == 0
    assert _scalar(sf, f"SELECT COUNT(*) - COUNT(DISTINCT ORDER_KEY||'-'||LINE_NUMBER) FROM {DB}.CURATED.LINEITEM") == 0
    assert _scalar(sf, f"SELECT COUNT(*) FROM {DB}.PRODUCT.SALES_DAILY_REVENUE") > 0
    assert _scalar(sf, f"SELECT MIN(NET_REVENUE) FROM {DB}.PRODUCT.SALES_DAILY_REVENUE") >= 0
    for s in ("ORDERS_STREAM", "LINEITEM_STREAM"):
        assert _scalar(sf, f"SELECT SYSTEM$STREAM_HAS_DATA('{DB}.RAW.{s}')") is False


def test_product_view_shape(sf):
    cols = [r[0] for r in _q(sf, f"SELECT COLUMN_NAME FROM {DB}.INFORMATION_SCHEMA.COLUMNS "
                                 f"WHERE TABLE_SCHEMA='PRODUCT' ORDER BY ORDINAL_POSITION")]
    assert "LAST_REFRESHED_AT" in cols and "_BUILT_AT" not in cols
    assert _scalar(sf, f"SELECT IS_SECURE FROM {DB}.INFORMATION_SCHEMA.VIEWS "
                       f"WHERE TABLE_SCHEMA='PRODUCT' AND TABLE_NAME='SALES_DAILY_REVENUE'") == "YES"
    assert _scalar(sf, f"SELECT COUNT(*) FROM {DB}.INFORMATION_SCHEMA.TABLES "
                       f"WHERE TABLE_SCHEMA='PRODUCT' AND TABLE_TYPE='BASE TABLE'") == 0


def test_task_graph_exists_and_is_suspended(sf):
    rows = _q(sf, f"SHOW TASKS IN DATABASE {DB}")
    names = {r[1]: r for r in rows}
    assert set(names) == {"T_ROOT", "T_LOAD_RAW", "T_MERGE_CURATED", "T_BUILD_MART", "T_QUALITY_CHECK", "T_FINALIZE"}
    # SHOW TASKS columns: created_on, name, id, database_name, schema_name, owner, comment,
    # warehouse, schedule, predecessors, state, ...
    assert all(r[10] == "suspended" for r in rows), [(r[1], r[10]) for r in rows]


def test_build_mart_predecessor(sf):
    rows = _q(sf, f"SHOW TASKS LIKE 'T_BUILD_MART' IN SCHEMA {DB}.CURATED")
    assert "T_MERGE_CURATED" in rows[0][9]
