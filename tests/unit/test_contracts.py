from pathlib import Path

import pytest
import yaml

from tools.contracts.lint import lint
from tools.contracts.model import load
from tools.contracts.validate import diff_schema

ROOT = Path(__file__).resolve().parents[2] / "contracts"
SALES = ROOT / "sales" / "sales_daily_revenue.yaml"


def _variant(tmp_path, folder, mutate):
    d = yaml.safe_load(SALES.read_text())
    mutate(d)
    p = tmp_path / folder / "c.yaml"
    p.parent.mkdir()
    p.write_text(yaml.safe_dump(d))
    return p


def _actual():
    return [(c.name, c.type, c.nullable) for c in load(SALES).columns]


def test_valid_contract_lints_clean():
    assert lint([SALES]) == []


def test_all_committed_contracts_lint_clean():
    assert lint(sorted(ROOT.rglob("*.yaml"))) == []


def test_domain_folder_mismatch(tmp_path):
    p = _variant(tmp_path, "customer", lambda d: None)
    assert any("domain" in e for e in lint([p]))


def test_quality_rule_unknown_column(tmp_path):
    p = _variant(tmp_path, "sales", lambda d: d["quality"].append({"metric": "NULL_COUNT", "column": "NOPE", "max": 0}))
    assert any("NOPE" in e for e in lint([p]))


def test_duplicate_column_and_bad_object(tmp_path):
    def m(d):
        d["columns"].append(dict(d["columns"][0]))
        d["object"] = "SALES_DB.CURATED.X"
    errs = lint([_variant(tmp_path, "sales", m)])
    assert any("duplicate" in e for e in errs) and any("PRODUCT" in e for e in errs)


def test_diff_schema_clean():
    assert diff_schema(load(SALES), _actual()) == []


def test_diff_schema_detects_missing_column():
    assert any("missing" in e and "NET_REVENUE" in e for e in diff_schema(load(SALES), _actual()[:-2] + _actual()[-1:]))


def test_diff_schema_detects_extra_column():
    assert any("extra" in e and "EXTRA" in e for e in diff_schema(load(SALES), _actual() + [("EXTRA", "TEXT", True)]))


def test_diff_schema_type_family_mismatch():
    a = [("ORDER_DATE", "TEXT", True) if n == "ORDER_DATE" else (n, t, nl) for n, t, nl in _actual()]
    assert any("ORDER_DATE" in e and "type" in e for e in diff_schema(load(SALES), a))


def test_diff_schema_nullability_mismatch():
    a = [(n, t, False) if n == "ORDER_DATE" else (n, t, nl) for n, t, nl in _actual()]
    assert any("ORDER_DATE" in e and "nullable" in e for e in diff_schema(load(SALES), a))


def test_diff_schema_number_precision_ok():
    a = [(n, "NUMBER(18,2)" if n == "NET_REVENUE" else t, nl) for n, t, nl in _actual()]
    assert diff_schema(load(SALES), a) == []


def test_schema_json_is_current():
    import json

    from tools.contracts.model import Contract

    assert json.loads((ROOT / "schema.json").read_text()) == Contract.model_json_schema()
