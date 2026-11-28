import json

import pytest
import snowflake.connector

pytestmark = pytest.mark.smoke

GOV = "PLATFORM_DB.GOVERNANCE"
TAGS = {"DOMAIN", "DATA_OWNER", "PII", "SENSITIVITY", "PRODUCT_TIER"}
ALLOWED = {
    "DOMAIN": {"SALES", "CUSTOMER", "MARKETING"},
    "PII": {"NONE", "CONTACT", "IDENTIFIER"},
    "SENSITIVITY": {"PUBLIC", "INTERNAL", "CONFIDENTIAL"},
    "PRODUCT_TIER": {"GOLD", "SILVER", "BRONZE"},
}


def test_five_tags_exist(sf):
    # SHOW TAGS columns: created_on, name, ...
    rows = sf(f"SHOW TAGS IN SCHEMA {GOV}", role="GOVERNANCE_ADMIN")
    assert {r[1] for r in rows} == TAGS


@pytest.mark.parametrize("tag", ALLOWED)
def test_tag_allowed_values(sf, tag):
    raw = sf(f"SELECT SYSTEM$GET_TAG_ALLOWED_VALUES('{GOV}.{tag}')", role="GOVERNANCE_ADMIN")[0][0]
    assert set(json.loads(raw)) == ALLOWED[tag]


@pytest.mark.parametrize("d,schema", [("SALES", "CURATED"), ("CUSTOMER", "CURATED"), ("MARKETING", "WORK")])
def test_engineers_can_apply_tags(sf, d, schema):
    role, tbl = f"{d}_ENGINEER", f"{d}_DB.{schema}.GOV_PROBE"
    sf(f"CREATE OR REPLACE TABLE {tbl} (C INT)", role=role)
    try:
        sf(f"ALTER TABLE {tbl} SET TAG {GOV}.DOMAIN = '{d}'", role=role)
        got = sf(f"SELECT SYSTEM$GET_TAG('{GOV}.DOMAIN', '{tbl}', 'TABLE')", role=role)[0][0]
        assert got == d
    finally:
        sf(f"DROP TABLE IF EXISTS {tbl}", role=role)


def test_invalid_tag_value_rejected(sf):
    tbl = "SALES_DB.CURATED.GOV_PROBE_BAD"
    sf(f"CREATE OR REPLACE TABLE {tbl} (C INT)", role="SALES_ENGINEER")
    try:
        with pytest.raises(snowflake.connector.errors.ProgrammingError, match="(?i)allowed"):
            sf(f"ALTER TABLE {tbl} SET TAG {GOV}.DOMAIN = 'FINANCE'", role="SALES_ENGINEER")
    finally:
        sf(f"DROP TABLE IF EXISTS {tbl}", role="SALES_ENGINEER")
