import json
from datetime import timedelta

import pytest

pytestmark = pytest.mark.smoke

RAW = "SALES_DB.RAW"
ROLE = "SALES_ENGINEER"


def _scalar(sf, sql):
    return sf(sql, role=ROLE)[0][0]


def test_raw_tables_have_load_metadata(sf):
    for tbl in ("ORDERS", "LINEITEM"):
        cols = {r[0] for r in sf(f"SELECT COLUMN_NAME FROM SALES_DB.INFORMATION_SCHEMA.COLUMNS "
                                 f"WHERE TABLE_SCHEMA='RAW' AND TABLE_NAME='{tbl}'", role=ROLE)}
        assert {"_LOADED_AT", "_BATCH_ID"} <= cols, tbl
    assert _scalar(sf, f"SELECT COUNT(*) FROM {RAW}.LOAD_WATERMARK WHERE SOURCE='ORDERS'") == 1


def test_load_next_batch_is_incremental(sf):
    w0 = _scalar(sf, f"SELECT LAST_DATE FROM {RAW}.LOAD_WATERMARK WHERE SOURCE='ORDERS'")
    b0 = _scalar(sf, f"SELECT COUNT(DISTINCT _BATCH_ID) FROM {RAW}.ORDERS")

    res = json.loads(_scalar(sf, f"CALL {RAW}.SP_LOAD_NEXT_BATCH(30)"))
    assert res["orders"] > 0 and res["lineitems"] > 0 and res["batch_id"]

    w1 = _scalar(sf, f"SELECT LAST_DATE FROM {RAW}.LOAD_WATERMARK WHERE SOURCE='ORDERS'")
    assert w1 == w0 + timedelta(days=30)
    assert _scalar(sf, f"SELECT COUNT(DISTINCT _BATCH_ID) FROM {RAW}.ORDERS") == b0 + 1

    bid = res["batch_id"]
    assert _scalar(sf, f"SELECT COUNT(*) FROM {RAW}.ORDERS WHERE _BATCH_ID='{bid}'") == res["orders"]
    assert _scalar(sf, f"SELECT COUNT(*) FROM {RAW}.ORDERS WHERE _BATCH_ID='{bid}' "
                       f"AND O_ORDERDATE NOT BETWEEN DATEADD(day,1,'{w0}') AND '{w1}'") == 0
    # every loaded line item has its order, from the same batch
    assert _scalar(sf, f"SELECT COUNT(*) FROM {RAW}.LINEITEM l WHERE l._BATCH_ID='{bid}' AND NOT EXISTS "
                       f"(SELECT 1 FROM {RAW}.ORDERS o WHERE o.O_ORDERKEY=l.L_ORDERKEY AND o._BATCH_ID=l._BATCH_ID)") == 0
    assert _scalar(sf, f"SELECT COUNT(*) FROM {RAW}.LINEITEM WHERE _BATCH_ID='{bid}'") == res["lineitems"]


def test_no_duplicate_orders_across_batches(sf):
    assert _scalar(sf, f"SELECT COUNT(*) - COUNT(DISTINCT O_ORDERKEY) FROM {RAW}.ORDERS") == 0
