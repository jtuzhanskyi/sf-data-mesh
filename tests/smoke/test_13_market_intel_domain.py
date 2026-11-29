import pytest
import snowflake.connector

pytestmark = pytest.mark.smoke

DENIED = r"(?i)does not exist|not authorized|insufficient privileges"


def test_database_and_schemas_exist(sf):
    names = {r[1] for r in sf("SHOW SCHEMAS IN DATABASE MARKET_INTEL_DB")}
    assert {"RAW", "CURATED", "PRODUCT", "SCHEMACHANGE"} <= names


def _grantees(sf, role):
    return {(r[2], r[3]) for r in sf(f"SHOW GRANTS OF ROLE {role}", role="SECURITYADMIN")}


def test_roles_exist_and_chain(sf):
    assert ("ROLE", "MARKET_INTEL_OWNER") in _grantees(sf, "MARKET_INTEL_ENGINEER")
    assert ("ROLE", "MARKET_INTEL_ENGINEER") in _grantees(sf, "MARKET_INTEL_CONSUMER")
    assert ("ROLE", "PLATFORM_ADMIN") in _grantees(sf, "MARKET_INTEL_OWNER")


def test_engineer_can_create_dynamic_table_in_curated(sf):
    role = "MARKET_INTEL_ENGINEER"
    base, t = "MARKET_INTEL_DB.RAW.T_PROBE_BASE", "MARKET_INTEL_DB.CURATED.T_PROBE"
    sf(f"CREATE OR REPLACE TABLE {base}(X INT)", role=role)  # dynamic tables need a base table
    try:
        sf(
            f"CREATE OR REPLACE DYNAMIC TABLE {t} TARGET_LAG='1 day' WAREHOUSE=WH_MARKET_INTEL AS SELECT X FROM {base}",
            role=role,
        )
        sf(f"DROP DYNAMIC TABLE {t}", role=role)
    finally:
        sf(f"DROP TABLE IF EXISTS {base}", role=role)


def test_marketing_engineer_reads_product_not_curated(sf):
    sf("USE SCHEMA MARKET_INTEL_DB.PRODUCT", role="MARKETING_ENGINEER")
    with pytest.raises(snowflake.connector.errors.ProgrammingError, match=DENIED):
        sf("USE SCHEMA MARKET_INTEL_DB.CURATED", role="MARKETING_ENGINEER")
