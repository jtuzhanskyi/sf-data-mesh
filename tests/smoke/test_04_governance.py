import json

import pytest
import snowflake.connector

pytestmark = pytest.mark.smoke

GOV = "PLATFORM_DB.GOVERNANCE"
TAGS = {"DOMAIN", "DATA_OWNER", "PII", "SENSITIVITY", "PRODUCT_TIER"}
ALLOWED = {
    "DOMAIN": {"SALES", "CUSTOMER", "MARKETING", "MARKET_INTEL"},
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


# ---------------- Task 4.2: mapping table + mask/filter functions ----------------
MASKED = "***MASKED***"


def test_region_access_seed(sf):
    rows = sf(f"SELECT ROLE_NAME, REGION_NAME FROM {GOV}.REGION_ACCESS", role="GOVERNANCE_ADMIN")
    assert set(rows) == {
        ("MARKETING_ENGINEER", "EUROPE"),
        ("MARKETING_ENGINEER", "AMERICA"),
        ("CUSTOMER_CONSUMER", "EUROPE"),
    }


@pytest.mark.parametrize(
    "role,expected",
    [("CUSTOMER_ENGINEER", "555-0100"), ("CUSTOMER_OWNER", "555-0100"),
     ("MARKETING_ENGINEER", MASKED), ("SALES_ENGINEER", MASKED)],
)
def test_mask_pii_string_per_role(sf, role, expected):
    assert sf(f"SELECT {GOV}.MASK_PII_STRING('555-0100', 'CUSTOMER')", role=role)[0][0] == expected


def test_mask_null_stays_null(sf):
    assert sf(f"SELECT {GOV}.MASK_PII_STRING(NULL, 'CUSTOMER')", role="MARKETING_ENGINEER")[0][0] is None


@pytest.mark.parametrize(
    "role,region,expected",
    [
        ("MARKETING_ENGINEER", "EUROPE", True),
        ("MARKETING_ENGINEER", "AMERICA", True),
        ("MARKETING_ENGINEER", "ASIA", False),
        ("CUSTOMER_ENGINEER", "ASIA", True),
        ("SALES_ENGINEER", "EUROPE", False),  # unmapped role = default deny
        ("MARKETING_ENGINEER", None, False),  # fail closed on NULL
        ("CUSTOMER_ENGINEER", None, True),
    ],
)
def test_region_allowed_matrix(sf, role, region, expected):
    arg = "NULL" if region is None else f"'{region}'"
    # the function scans REGION_ACCESS, so the role needs a warehouse of its own domain
    got = sf(f"SELECT {GOV}.REGION_ALLOWED({arg})", role=role, warehouse=f"WH_{role.split('_')[0]}")
    assert got[0][0] is expected


def test_mapping_table_is_central_owned(sf):
    # give each role its own warehouse and match the error, so a missing warehouse can't mask a bad grant
    denied = "(?i)not authorized|insufficient privileges"
    with pytest.raises(snowflake.connector.errors.ProgrammingError, match=denied):
        sf(f"SELECT * FROM {GOV}.REGION_ACCESS", role="MARKETING_ENGINEER", warehouse="WH_MARKETING")
    with pytest.raises(snowflake.connector.errors.ProgrammingError, match=denied):
        sf(f"INSERT INTO {GOV}.REGION_ACCESS VALUES ('CUSTOMER_ENGINEER', 'ASIA')",
           role="CUSTOMER_ENGINEER", warehouse="WH_CUSTOMER")


def test_end_to_end_secure_view_probe(sf):
    view = "CUSTOMER_DB.PRODUCT.GOV_PROBE"
    sf(
        f"CREATE OR REPLACE SECURE VIEW {view} AS "
        f"SELECT REGION, {GOV}.MASK_PII_STRING(PHONE, 'CUSTOMER') AS PHONE "
        f"FROM (VALUES ('EUROPE','555'),('ASIA','666')) AS T(REGION, PHONE) "
        f"WHERE {GOV}.REGION_ALLOWED(REGION)",
        role="CUSTOMER_ENGINEER",
    )
    try:
        got = sf(f"SELECT * FROM {view}", role="CUSTOMER_ENGINEER", warehouse="WH_CUSTOMER")
        assert set(got) == {("EUROPE", "555"), ("ASIA", "666")}
        got = sf(f"SELECT * FROM {view}", role="MARKETING_ENGINEER", warehouse="WH_MARKETING")
        assert got == [("EUROPE", MASKED)]
        # consumers reach the functions only through the view (no direct USAGE): mapped to EUROPE only
        got = sf(f"SELECT * FROM {view}", role="CUSTOMER_CONSUMER", warehouse="WH_CUSTOMER")
        assert got == [("EUROPE", MASKED)]
    finally:
        sf(f"DROP VIEW IF EXISTS {view}", role="CUSTOMER_ENGINEER")


def test_secondary_roles_all_defeats_masking(_conn):
    """Characterization: documents why the sf fixture runs USE SECONDARY ROLES NONE
    and why SVC_DEPLOYER has DEFAULT_SECONDARY_ROLES = ()."""
    cur = _conn.cursor()
    try:
        cur.execute("USE ROLE MARKETING_ENGINEER")
        cur.execute("USE SECONDARY ROLES ALL")
        cur.execute(f"SELECT {GOV}.MASK_PII_STRING('555', 'CUSTOMER')")
        assert cur.fetchone()[0] == "555"
    finally:
        cur.execute("USE SECONDARY ROLES NONE")
        cur.close()


def test_function_replace_keeps_grants():
    """Review fix: R__ scripts re-run only when their own checksum changes, so editing a function body
    must not wipe the USAGE grants given by R__grants.sql (CREATE OR REPLACE ... COPY GRANTS)."""
    import pathlib
    import re

    sql = pathlib.Path("migrations/governance/R__functions.sql").read_text()
    stmts = re.findall(r"CREATE OR REPLACE[^$]*?AS\s*\$\$", sql, flags=re.S)
    assert len(stmts) == 2
    assert all("COPY GRANTS" in s for s in stmts)
