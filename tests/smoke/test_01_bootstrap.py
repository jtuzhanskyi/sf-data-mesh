import pytest

pytestmark = pytest.mark.smoke


def test_deployer_identity(sf):
    assert sf("SELECT CURRENT_USER()")[0][0] == "SVC_DEPLOYER"


def test_deployer_has_roles(sf):
    granted = {r[3] for r in sf("SHOW GRANTS TO USER SVC_DEPLOYER", role="SECURITYADMIN") if r[2] == "ROLE"}
    assert {"PLATFORM_ADMIN", "GOVERNANCE_ADMIN", "SECURITYADMIN"} <= granted


def test_capability_roles_exist(sf):
    names = {r[1] for r in sf("SHOW ROLES")}
    assert {"TASK_OPERATOR", "DQ_OPERATOR", "SAMPLE_READER"} <= names


def test_sample_data_readable(sf):
    assert sf("SELECT COUNT(*) FROM SNOWFLAKE_SAMPLE_DATA.TPCH_SF1.REGION", role="SAMPLE_READER")[0][0] == 5


def test_secondary_roles_disabled(sf):
    # intent: no secondary role is active in the session
    value = sf("SELECT CURRENT_SECONDARY_ROLES()")[0][0]
    assert '"value":""' in value.replace(" ", "")
