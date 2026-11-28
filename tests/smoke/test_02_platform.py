import pytest

pytestmark = pytest.mark.smoke


def test_platform_db_schemas(sf):
    names = {r[1] for r in sf("SHOW SCHEMAS IN DATABASE PLATFORM_DB")}
    assert names == {"GOVERNANCE", "CONTRACTS", "MONITORING", "SCHEMACHANGE", "PUBLIC", "INFORMATION_SCHEMA"}


def test_wh_platform_config(sf):
    # SHOW WAREHOUSES columns: name(0) state type size(3) running queued is_default is_current auto_suspend(8) auto_resume(9)
    row = sf("SHOW WAREHOUSES LIKE 'WH_PLATFORM'")[0]
    assert row[0] == "WH_PLATFORM"
    assert row[3].replace("-", "").upper() == "XSMALL"
    assert int(row[8]) == 60
    assert str(row[9]).lower() == "true"


def test_governance_admin_can_use_schema(sf):
    sf("USE SCHEMA PLATFORM_DB.GOVERNANCE", role="GOVERNANCE_ADMIN")
