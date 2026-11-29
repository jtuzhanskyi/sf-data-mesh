from pathlib import Path

import pytest
import yaml

pytestmark = pytest.mark.smoke

CONTRACTS = Path(__file__).resolve().parents[2] / "contracts"
DENIED = r"(?i)insufficient|does not exist or not authorized"
RESULTS = "PLATFORM_DB.MONITORING.QUALITY_RESULTS"


def _contract(domain, name):
    return yaml.safe_load((CONTRACTS / domain / f"{name}.yaml").read_text())


def test_registry_matches_contracts(sf):
    rows = sf("SELECT NAME, DOMAIN, TIER FROM PLATFORM_DB.CONTRACTS.PRODUCTS ORDER BY NAME")
    assert rows == [("customer_profile", "CUSTOMER", "SILVER"), ("sales_daily_revenue", "SALES", "GOLD")]
    for domain, name in (("customer", "customer_profile"), ("sales", "sales_daily_revenue")):
        n = sf(f"SELECT COUNT(*) FROM PLATFORM_DB.CONTRACTS.CONTRACT_RULES WHERE PRODUCT = '{name}'")[0][0]
        assert n == len(_contract(domain, name)["quality"])


def test_consumer_cannot_touch_monitoring(sf):
    with pytest.raises(Exception, match=DENIED):
        sf(f"INSERT INTO {RESULTS} VALUES ('x','ROW_COUNT','*',1,CURRENT_TIMESTAMP())", role="MARKETING_CONSUMER")
    with pytest.raises(Exception, match=DENIED):
        sf("SELECT * FROM PLATFORM_DB.MONITORING.DATA_QUALITY", role="MARKETING_CONSUMER")


def test_view_breach_logic(sf):
    sf(
        f"INSERT INTO {RESULTS} VALUES ('sales_daily_revenue','NEGATIVE_REVENUE_COUNT','NET_REVENUE',987654,"
        "DATEADD('minute', 5, CURRENT_TIMESTAMP()))"
    )
    try:
        rows = sf(
            "SELECT IS_BREACH FROM PLATFORM_DB.MONITORING.DATA_QUALITY "
            "WHERE PRODUCT='sales_daily_revenue' AND METRIC='NEGATIVE_REVENUE_COUNT'"
        )
        assert rows == [(True,)]
    finally:
        sf(f"DELETE FROM {RESULTS} WHERE VALUE = 987654")


def test_rule_without_result_is_not_breach(sf):
    sf("INSERT INTO PLATFORM_DB.CONTRACTS.CONTRACT_RULES VALUES ('zz_test','ROW_COUNT','*',1,NULL)")
    try:
        rows = sf("SELECT IS_BREACH FROM PLATFORM_DB.MONITORING.DATA_QUALITY WHERE PRODUCT='zz_test'")
        assert rows == [(None,)]
    finally:
        sf("DELETE FROM PLATFORM_DB.CONTRACTS.CONTRACT_RULES WHERE PRODUCT = 'zz_test'")
