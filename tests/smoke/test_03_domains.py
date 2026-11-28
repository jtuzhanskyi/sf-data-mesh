import pytest
import snowflake.connector

pytestmark = pytest.mark.smoke

PRODUCER_SCHEMAS = {"RAW", "CURATED", "PRODUCT", "SCHEMACHANGE", "PUBLIC", "INFORMATION_SCHEMA"}
EXPECTED = {
    "SALES_DB": PRODUCER_SCHEMAS,
    "CUSTOMER_DB": PRODUCER_SCHEMAS,
    "MARKETING_DB": {"WORK", "REPORTING", "SCHEMACHANGE", "PUBLIC", "INFORMATION_SCHEMA"},
}


@pytest.mark.parametrize("db", EXPECTED)
def test_domain_schemas(sf, db):
    assert {r[1] for r in sf(f"SHOW SCHEMAS IN DATABASE {db}")} == EXPECTED[db]


@pytest.mark.parametrize("d", ["SALES", "CUSTOMER", "MARKETING"])
def test_domain_warehouse(sf, d):
    row = sf(f"SHOW WAREHOUSES LIKE 'WH_{d}'")[0]
    assert row[3].replace("-", "").upper() == "XSMALL"
    assert int(row[8]) == 60  # auto_suspend


def _grantees(sf, role):
    # SHOW GRANTS OF ROLE columns: created_on, role, granted_to, grantee_name, granted_by
    return {(r[2], r[3]) for r in sf(f"SHOW GRANTS OF ROLE {role}", role="SECURITYADMIN")}


def test_role_hierarchy(sf):
    assert ("ROLE", "SALES_OWNER") in _grantees(sf, "SALES_ENGINEER")
    assert ("ROLE", "SALES_ENGINEER") in _grantees(sf, "SALES_CONSUMER")
    assert ("ROLE", "PLATFORM_ADMIN") in _grantees(sf, "SALES_OWNER")


def test_engineer_has_capability_roles(sf):
    for cap in ("TASK_OPERATOR", "DQ_OPERATOR", "SAMPLE_READER"):
        assert ("ROLE", "CUSTOMER_ENGINEER") in _grantees(sf, cap)


def test_marketing_reaches_only_product(sf):
    sf("USE SCHEMA SALES_DB.PRODUCT", role="MARKETING_ENGINEER")
    sf("USE SCHEMA CUSTOMER_DB.PRODUCT", role="MARKETING_ENGINEER")
    for blocked in ("SALES_DB.CURATED", "SALES_DB.RAW", "CUSTOMER_DB.CURATED"):
        with pytest.raises(snowflake.connector.errors.ProgrammingError):
            sf(f"USE SCHEMA {blocked}", role="MARKETING_ENGINEER")


def test_engineer_can_create_in_own_layers(sf):
    sf("CREATE OR REPLACE TABLE SALES_DB.RAW.T_SMOKE(X INT)", role="SALES_ENGINEER")
    sf("DROP TABLE SALES_DB.RAW.T_SMOKE", role="SALES_ENGINEER")
    sf("CREATE OR REPLACE TABLE SALES_DB.SCHEMACHANGE.T_SMOKE(X INT)", role="SALES_ENGINEER")
    sf("DROP TABLE SALES_DB.SCHEMACHANGE.T_SMOKE", role="SALES_ENGINEER")
