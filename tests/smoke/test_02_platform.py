import pytest

pytestmark = pytest.mark.smoke


def test_platform_db_schemas(sf):
    names = {r[1] for r in sf("SHOW SCHEMAS IN DATABASE PLATFORM_DB")}
    assert names == {"GOVERNANCE", "CONTRACTS", "MONITORING", "SCHEMACHANGE", "PUBLIC", "INFORMATION_SCHEMA"}


def test_wh_platform_config(sf):
    # SHOW WAREHOUSES columns: name, state, type, size, ..., auto_suspend (index 10)
    row = sf("SHOW WAREHOUSES LIKE 'WH_PLATFORM'")[0]
    assert row[3].replace("-", "").upper() == "XSMALL"
    assert 60 in [c for c in row if isinstance(c, int)] or "60" in [str(c) for c in row]


def test_governance_admin_can_use_schema(sf):
    sf("USE SCHEMA PLATFORM_DB.GOVERNANCE", role="GOVERNANCE_ADMIN")
