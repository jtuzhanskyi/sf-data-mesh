from pathlib import Path

import pytest
import yaml
from snowflake.connector.errors import ProgrammingError

pytestmark = pytest.mark.smoke

DB = "MARKET_INTEL_DB"
VIEWS = ("NEWS_SIGNALS", "NEWS_ALERTS")
DISCLAIMER = "AI-generated, not financial advice"
DENIED = r"(?i)insufficient|does not exist or not authorized"
CONTRACT = Path(__file__).resolve().parents[2] / "contracts" / "market_intel" / "news_signals.yaml"


def _signals_or_skip(sf):
    # DT is created SUSPENDED/ON_SCHEDULE: querying before the first refresh raises 002741; empty means no data yet.
    try:
        n = sf(f"SELECT COUNT(*) FROM {DB}.CURATED.NEWS_SIGNALS", role="MARKET_INTEL_ENGINEER")[0][0]
    except ProgrammingError as e:
        if e.errno == 2741:
            pytest.skip("NEWS_SIGNALS not initialized yet")
        raise
    if n == 0:
        pytest.skip("NEWS_SIGNALS is empty (dynamic tables not refreshed yet)")
    return n


def test_product_views_exist_and_secure(sf):
    rows = sf(f'SHOW VIEWS IN SCHEMA {DB}.PRODUCT ->> SELECT "name", "is_secure" FROM $1', role="MARKET_INTEL_ENGINEER")
    secure = {r[0]: r[1] for r in rows}
    for v in VIEWS:
        assert secure.get(v) == "true", v
    for v in VIEWS:
        get = lambda tag: sf(f"SELECT SYSTEM$GET_TAG('PLATFORM_DB.GOVERNANCE.{tag}', '{DB}.PRODUCT.{v}', 'TABLE')")[0][0]
        assert (get("DOMAIN"), get("DATA_OWNER"), get("PRODUCT_TIER")) == ("MARKET_INTEL", "market-intel-team", "SILVER")


def test_views_carry_disclaimer_column(sf):
    for v in VIEWS:
        cols = [r[0] for r in sf(f"SELECT COLUMN_NAME FROM {DB}.INFORMATION_SCHEMA.COLUMNS "
                                 f"WHERE TABLE_SCHEMA='PRODUCT' AND TABLE_NAME='{v}'", role="MARKET_INTEL_ENGINEER")]
        assert "DISCLAIMER" in cols, v
        got = sf(f"SELECT DISTINCT DISCLAIMER FROM {DB}.PRODUCT.{v}", role="MARKET_INTEL_ENGINEER")
        assert got in ([], [(DISCLAIMER,)]), got


def test_marketing_engineer_can_select_product_view(sf):
    _signals_or_skip(sf)
    for v in VIEWS:
        sf(f"SELECT COUNT(*) FROM {DB}.PRODUCT.{v}", role="MARKETING_ENGINEER")
    assert sf(f"SELECT COUNT(*) FROM {DB}.PRODUCT.NEWS_SIGNALS", role="MARKETING_ENGINEER")[0][0] > 0


def test_marketing_engineer_cannot_read_market_intel_curated(sf):
    # Positive control: the owning engineer can read it, so the denial below is about privileges, not a missing object.
    _signals_or_skip(sf)
    with pytest.raises(Exception, match=DENIED):
        sf(f"SELECT COUNT(*) FROM {DB}.CURATED.NEWS_SIGNALS", role="MARKETING_ENGINEER")


def test_contract_registered(sf):
    rows = sf("SELECT DOMAIN, TIER, OBJECT FROM PLATFORM_DB.CONTRACTS.PRODUCTS WHERE NAME='news_signals'")
    assert rows == [("MARKET_INTEL", "SILVER", f"{DB}.PRODUCT.NEWS_SIGNALS")]
    n = sf("SELECT COUNT(*) FROM PLATFORM_DB.CONTRACTS.CONTRACT_RULES WHERE PRODUCT='news_signals'")[0][0]
    assert n == len(yaml.safe_load(CONTRACT.read_text())["quality"]) == 6


def test_quality_procedure_runs(sf):
    _signals_or_skip(sf)
    assert sf(f"CALL {DB}.CURATED.SP_RUN_QUALITY_CHECKS()", role="MARKET_INTEL_ENGINEER")[0][0] == "6 checks"
    rows = sf("SELECT METRIC, IS_BREACH FROM PLATFORM_DB.MONITORING.DATA_QUALITY WHERE PRODUCT='news_signals'")
    assert len(rows) == 6, rows
    # FRESHNESS breaches when the news ages past 30 days (real ageing, not a code defect; cf. test_10).
    gated = [(m, b) for m, b in rows if m != "FRESHNESS"]
    assert len(gated) == 5 and all(b is False for _, b in gated), rows
