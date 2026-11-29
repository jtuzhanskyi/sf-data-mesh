from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from tools.contracts.generate import generate, render_checks_sql, render_domain_checks_sql, render_registry_sql
from tools.contracts.model import Contract, load

ROOT = Path(__file__).resolve().parents[2] / "contracts"
SALES = load(ROOT / "sales" / "sales_daily_revenue.yaml")
CUSTOMER = load(ROOT / "customer" / "customer_profile.yaml")
NEWS = load(ROOT / "market_intel" / "news_signals.yaml")
INSERT = "INSERT INTO PLATFORM_DB.MONITORING.QUALITY_RESULTS"


def test_checks_sql_has_one_insert_per_rule():
    assert render_checks_sql(SALES).count(INSERT) == 5
    assert render_checks_sql(CUSTOMER).count(INSERT) == 3


def test_duplicate_multicolumn():
    sql = render_checks_sql(SALES)
    assert "SELECT DISTINCT ORDER_DATE, NATION_KEY, ORDER_PRIORITY FROM SALES_DB.PRODUCT.SALES_DAILY_REVENUE" in sql
    assert "'ORDER_DATE,NATION_KEY,ORDER_PRIORITY'" in sql


def test_freshness_and_rowcount_bounds():
    reg = render_registry_sql([SALES, CUSTOMER])
    assert "('sales_daily_revenue', 'FRESHNESS', 'LAST_REFRESHED_AT', NULL, 86400)" in reg
    assert "('sales_daily_revenue', 'ROW_COUNT', '*', 1, NULL)" in reg


def test_output_is_deterministic():
    assert render_checks_sql(SALES) == render_checks_sql(SALES)
    assert render_registry_sql([SALES, CUSTOMER]) == render_registry_sql([CUSTOMER, SALES])


def test_check_mode_detects_drift(tmp_path):
    written = generate(ROOT, tmp_path, check=False)
    assert len(written) == 4
    assert generate(ROOT, tmp_path, check=True) == []
    victim = tmp_path / "migrations" / "sales" / "R__quality_checks.sql"
    victim.write_text(victim.read_text() + "-- tampered\n")
    assert generate(ROOT, tmp_path, check=True) == [str(victim.relative_to(tmp_path))]


def test_name_pattern_rejects_quote():
    d = yaml.safe_load((ROOT / "sales" / "sales_daily_revenue.yaml").read_text())
    d["name"] = "a'b"
    with pytest.raises(ValidationError):
        Contract.model_validate(d)


@pytest.mark.parametrize("mutate", [
    lambda d: d.update(owner="x'); DROP TABLE t; --"),
    lambda d: d["columns"][0].update(name="A'B"),
])
def test_free_strings_rejected(mutate):
    d = yaml.safe_load((ROOT / "sales" / "sales_daily_revenue.yaml").read_text())
    mutate(d)
    with pytest.raises(ValidationError):
        Contract.model_validate(d)


OTHER = SALES.model_copy(update={"name": "other_product", "object": "SALES_DB.PRODUCT.OTHER_PRODUCT"})


def test_domain_checks_include_every_contract():
    sql = render_domain_checks_sql("SALES", [OTHER, SALES])
    assert sql.count(INSERT) == 10
    assert "'sales_daily_revenue'" in sql and "'other_product'" in sql
    assert "RETURN '10 checks'" in sql
    assert sql.count("CREATE OR REPLACE PROCEDURE SALES_DB.CURATED.SP_RUN_QUALITY_CHECKS()") == 1
    assert render_domain_checks_sql("SALES", [SALES, OTHER]) == sql  # order-independent


def test_single_contract_domain_output_unchanged():
    assert render_domain_checks_sql("SALES", [SALES]) == render_checks_sql(SALES)


def test_generate_one_file_per_domain(tmp_path):
    src = tmp_path / "contracts"
    for d in ("sales", "customer"):
        (src / d).mkdir(parents=True)
    (src / "customer" / "customer_profile.yaml").write_text((ROOT / "customer" / "customer_profile.yaml").read_text())
    (src / "sales" / "sales_daily_revenue.yaml").write_text((ROOT / "sales" / "sales_daily_revenue.yaml").read_text())
    extra = yaml.safe_load((ROOT / "sales" / "sales_daily_revenue.yaml").read_text())
    extra.update(name="other_product", object="SALES_DB.PRODUCT.OTHER_PRODUCT")
    (src / "sales" / "other_product.yaml").write_text(yaml.safe_dump(extra))
    out = tmp_path / "out"
    written = generate(src, out, check=False)
    assert sorted(written) == [
        "migrations/customer/R__quality_checks.sql",
        "migrations/platform/R__contract_registry.sql",
        "migrations/sales/R__quality_checks.sql",
    ]
    assert (out / "migrations/sales/R__quality_checks.sql").read_text().count(INSERT) == 10


def test_invalid_signal_metric_sql():
    assert "COUNT_IF(SIGNAL IS NULL OR SIGNAL NOT IN ('BUY','SELL','HOLD'))" in render_checks_sql(NEWS)


def test_invalid_confidence_metric_sql():
    assert "COUNT_IF(CONFIDENCE IS NULL OR CONFIDENCE < 0 OR CONFIDENCE > 1)" in render_checks_sql(NEWS)


def test_market_intel_contract_lints_clean():
    from tools.contracts.lint import lint
    assert lint([ROOT / "market_intel" / "news_signals.yaml"]) == []
