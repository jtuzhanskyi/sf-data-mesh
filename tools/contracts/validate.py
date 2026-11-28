"""Compare a contract with the deployed object's columns (INFORMATION_SCHEMA)."""
import re

from .model import Contract


def _family(t: str) -> str:
    return re.sub(r"\(.*\)", "", t).strip().upper()


def diff_schema(contract: Contract, actual: list[tuple[str, str, bool]]) -> list[str]:
    """actual: (name, type, nullable). Type compared by family (NUMBER(18,2) ~ NUMBER)."""
    errors: list[str] = []
    act = {n.upper(): (t, nl) for n, t, nl in actual}
    want = {c.name.upper(): c for c in contract.columns}
    for n, c in want.items():
        if n not in act:
            errors.append(f"missing column {n}")
            continue
        t, nl = act[n]
        if _family(t) != _family(c.type):
            errors.append(f"column {n}: type {_family(t)} != contract {_family(c.type)}")
        if nl != c.nullable:
            errors.append(f"column {n}: nullable {nl} != contract {c.nullable}")
    for n in act:
        if n not in want:
            errors.append(f"extra column {n} not in contract")
    return errors


def fetch_columns(conn, fqn: str) -> list[tuple[str, str, bool]]:
    db, schema, table = fqn.split(".")
    cur = conn.cursor()
    try:
        cur.execute(
            f"SELECT column_name, data_type, is_nullable FROM {db}.INFORMATION_SCHEMA.COLUMNS "
            "WHERE table_schema = %s AND table_name = %s ORDER BY ordinal_position",
            (schema, table),
        )
        return [(n, t, nl == "YES") for n, t, nl in cur.fetchall()]
    finally:
        cur.close()
