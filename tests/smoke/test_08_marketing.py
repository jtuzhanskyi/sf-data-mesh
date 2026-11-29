import pytest
import snowflake.connector.errors as sfe

pytestmark = pytest.mark.smoke

ROLE = "MARKETING_ENGINEER"
VIEW = "MARKETING_DB.REPORTING.NATION_REVENUE_VS_CUSTOMER_BASE"


def test_view_only_shows_allowed_regions(sf):
    rows = sf(f"SELECT NATION_NAME, REGION_NAME, NET_REVENUE, CUSTOMER_COUNT, TOP_MARKET_SEGMENT FROM {VIEW}", role=ROLE)
    assert rows
    assert {r[1] for r in rows} <= {"EUROPE", "AMERICA"}
    assert all(r[2] is not None and r[3] > 0 and r[4] for r in rows)


def test_view_grain_is_one_row_per_nation(sf):
    assert sf(f"SELECT COUNT(*) - COUNT(DISTINCT NATION_NAME) FROM {VIEW}", role=ROLE)[0][0] == 0


@pytest.mark.parametrize("obj", [
    "SALES_DB.CURATED.MART_DAILY_REVENUE",
    "SALES_DB.RAW.ORDERS",
    "SALES_DB.RAW.ORDER_EVENTS_EXT",
    "CUSTOMER_DB.CURATED.MART_CUSTOMER_PROFILE",
    "CUSTOMER_DB.RAW.CUSTOMER",
])
def test_consumer_cannot_read_beyond_product(sf, obj):
    with pytest.raises(sfe.ProgrammingError):
        sf(f"SELECT 1 FROM {obj} LIMIT 1", role=ROLE)
