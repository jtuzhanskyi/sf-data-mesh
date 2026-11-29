import pytest
from snowflake.connector.errors import ProgrammingError

pytestmark = pytest.mark.smoke

ENG = "MARKET_INTEL_ENGINEER"
CUR = "MARKET_INTEL_DB.CURATED"
DTS = {"NEWS_AI", "NEWS_SIGNALS", "NEWS_ALERTS"}


def _dt_props(sf):
    """{name: (refresh_mode, target_lag)}; the pipe operator keeps SHOW + projection in one statement."""
    rows = sf(
        f'SHOW DYNAMIC TABLES IN SCHEMA {CUR} ->> SELECT "name", "refresh_mode", "target_lag" FROM $1',
        role=ENG,
    )
    return {r[0]: (r[1], r[2]) for r in rows}


def _signals_or_skip(sf):
    # INITIALIZE = ON_SCHEDULE + created SUSPENDED: querying before the first refresh raises 002741.
    try:
        n = sf(f"SELECT COUNT(*) FROM {CUR}.NEWS_SIGNALS", role=ENG)[0][0]
    except ProgrammingError as e:
        if e.errno == 2741:
            pytest.skip("NEWS_SIGNALS not initialized yet (no refresh has run)")
        raise
    if n == 0:
        pytest.skip("NEWS_SIGNALS is empty (dynamic tables not refreshed yet)")


def test_three_dynamic_tables_exist(sf):
    assert DTS <= set(_dt_props(sf))


def test_refresh_mode_is_incremental(sf):
    props = _dt_props(sf)
    for name in DTS:
        assert props[name][0] == "INCREMENTAL", name


def test_target_lag_one_minute(sf):
    props = _dt_props(sf)
    for name in DTS:
        assert props[name][1] == "1 minute", (name, props[name][1])


def test_signals_values_valid(sf):
    _signals_or_skip(sf)
    bad = sf(
        f"""SELECT COUNT(*) FROM {CUR}.NEWS_SIGNALS
            WHERE (SIGNAL IS NOT NULL AND SIGNAL NOT IN ('BUY','SELL','HOLD'))
               OR (CONFIDENCE IS NOT NULL AND (CONFIDENCE < 0 OR CONFIDENCE > 1))""",
        role=ENG,
    )[0][0]
    assert bad == 0


def test_alerts_only_strong(sf):
    _signals_or_skip(sf)
    bad = sf(
        f"""SELECT COUNT(*) FROM {CUR}.NEWS_ALERTS a
            WHERE a.SIGNAL NOT IN ('BUY','SELL') OR a.CONFIDENCE IS NULL OR a.CONFIDENCE < 0.8
               OR a.ARTICLE_ID NOT IN (SELECT ARTICLE_ID FROM {CUR}.NEWS_SIGNALS)""",
        role=ENG,
    )[0][0]
    assert bad == 0


def test_article_id_unique_in_signals(sf):
    _signals_or_skip(sf)
    dup = sf(
        f"SELECT COUNT(*) - COUNT(DISTINCT ARTICLE_ID) FROM {CUR}.NEWS_SIGNALS",
        role=ENG,
    )[0][0]
    assert dup == 0
