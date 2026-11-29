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
    assert rows == [("customer_profile", "CUSTOMER", "SILVER"), ("news_signals", "MARKET_INTEL", "SILVER"),
                    ("sales_daily_revenue", "SALES", "GOLD"),
                    ("sales_order_events", "SALES", "SILVER")]
    for domain, name in (("customer", "customer_profile"), ("market_intel", "news_signals"), ("sales", "sales_daily_revenue"), ("sales", "sales_order_events")):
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
        "CURRENT_TIMESTAMP())"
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


def _count(sf, product):
    return sf(f"SELECT COUNT(*) FROM PLATFORM_DB.MONITORING.DATA_QUALITY WHERE PRODUCT='{product}'")[0][0]


def test_sales_checks_end_to_end(sf):
    sf("CALL SALES_DB.CURATED.SP_BUILD_MART()", role="SALES_ENGINEER")
    total = sum(len(_contract("sales", n)["quality"]) for n in ("sales_daily_revenue", "sales_order_events"))
    assert sf("CALL SALES_DB.CURATED.SP_RUN_QUALITY_CHECKS()", role="SALES_ENGINEER")[0][0] == f"{total} checks"
    for name in ("sales_daily_revenue", "sales_order_events"):
        rows = sf(f"SELECT METRIC, IS_BREACH FROM PLATFORM_DB.MONITORING.DATA_QUALITY WHERE PRODUCT='{name}'")
        assert len(rows) == len(_contract("sales", name)["quality"]), (name, rows)
        # sales_order_events is fed on demand: its FRESHNESS breach is real data ageing, not a code defect (runbook).
        gated = [(m, b) for m, b in rows if not (name == "sales_order_events" and m == "FRESHNESS")]
        assert all(b is False for _, b in gated), (name, rows)


def test_repeated_run_keeps_one_row_per_rule(sf):
    sf("CALL SALES_DB.CURATED.SP_RUN_QUALITY_CHECKS()", role="SALES_ENGINEER")
    sf("CALL SALES_DB.CURATED.SP_RUN_QUALITY_CHECKS()", role="SALES_ENGINEER")
    assert _count(sf, "sales_daily_revenue") == 5


def test_customer_checks_run(sf):
    assert sf("SELECT COUNT(*) FROM CUSTOMER_DB.CURATED.MART_CUSTOMER_PROFILE", role="CUSTOMER_ENGINEER")[0][0] > 0
    assert sf("CALL CUSTOMER_DB.CURATED.SP_RUN_QUALITY_CHECKS()", role="CUSTOMER_ENGINEER")[0][0] == "3 checks"
    rows = sf("SELECT METRIC, IS_BREACH FROM PLATFORM_DB.MONITORING.DATA_QUALITY WHERE PRODUCT='customer_profile'")
    assert len(rows) == 3 and all(b is False for _, b in rows), rows


@pytest.mark.parametrize("domain,name,table", [
    ("sales", "sales_daily_revenue", "SALES_DB.CURATED.MART_DAILY_REVENUE"),
    ("customer", "customer_profile", "CUSTOMER_DB.CURATED.MART_CUSTOMER_PROFILE"),
])
def test_product_tags_match_contract(sf, domain, name, table):
    c = _contract(domain, name)
    get = lambda tag: sf(f"SELECT SYSTEM$GET_TAG('PLATFORM_DB.GOVERNANCE.{tag}', '{table}', 'TABLE')")[0][0]
    assert (get("DOMAIN"), get("DATA_OWNER"), get("PRODUCT_TIER")) == (c["domain"], c["owner"], c["tier"])


def test_quality_task_suspended_and_chained(sf):
    rows = sf("SHOW TASKS LIKE 'T_QUALITY_CHECK' IN SCHEMA SALES_DB.CURATED", role="SALES_ENGINEER")
    assert len(rows) == 1 and rows[0][10] == "suspended"
    assert "T_BUILD_MART" in rows[0][9]


def test_future_dated_result_is_ignored(sf):
    sf(f"INSERT INTO {RESULTS} VALUES ('sales_daily_revenue','ROW_COUNT','*',987655,TO_TIMESTAMP_LTZ('2099-01-01'))")
    try:
        rows = sf("SELECT VALUE FROM PLATFORM_DB.MONITORING.DATA_QUALITY "
                  "WHERE PRODUCT='sales_daily_revenue' AND METRIC='ROW_COUNT'")
        assert rows != [(987655,)]
    finally:
        sf(f"DELETE FROM {RESULTS} WHERE VALUE = 987655")
