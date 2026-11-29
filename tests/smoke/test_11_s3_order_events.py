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
