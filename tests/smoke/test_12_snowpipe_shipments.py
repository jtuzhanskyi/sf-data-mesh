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


def test_pipe_running(sf):
    status = json.loads(sf(f"SELECT SYSTEM$PIPE_STATUS('{PIPE}')", role=ENG)[0][0])
    assert status["executionState"] == "RUNNING"


def test_landing_table_columns(sf):
    cols = {r[0] for r in sf(f"DESC TABLE {LANDING}", role=ENG)}
    assert {"VALUE", "FILE_NAME", "FILE_ROW_NUMBER", "LOADED_AT"} <= cols
