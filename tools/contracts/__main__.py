import json
import os
import sys
from pathlib import Path

from .generate import generate
from .lint import lint
from .model import Contract, load
from .validate import diff_schema, fetch_columns


def _files(root: str) -> list[Path]:
    return sorted(Path(root).rglob("*.yaml"))


def _connect(domain: str):
    import snowflake.connector
    from cryptography.hazmat.primitives import serialization as s

    with open(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], "rb") as f:
        key = s.load_pem_private_key(f.read(), password=None).private_bytes(
            s.Encoding.DER, s.PrivateFormat.PKCS8, s.NoEncryption()
        )
    conn = snowflake.connector.connect(
        account=f"{os.environ['SNOWFLAKE_ORGANIZATION_NAME']}-{os.environ['SNOWFLAKE_ACCOUNT_NAME']}",
        user=os.environ.get("SNOWFLAKE_USER", "SVC_DEPLOYER"),
        private_key=key,
    )
    cur = conn.cursor()
    cur.execute(f"USE ROLE {domain}_ENGINEER")
    cur.execute(f"USE WAREHOUSE WH_{domain}")
    cur.close()
    return conn


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("lint", "validate", "schema", "generate"):
        print("usage: python -m tools.contracts {lint|validate} <contracts-dir> | generate <contracts-dir> [--check] | schema", file=sys.stderr)
        return 2
    cmd = argv[0]
    if cmd == "schema":
        print(json.dumps(Contract.model_json_schema(), indent=2))
        return 0
    if len(argv) < 2:
        print("missing contracts dir", file=sys.stderr)
        return 2
    files = _files(argv[1])
    errors = lint(files)
    if cmd == "generate":
        if errors:
            for e in errors:
                print(f"ERROR {e}")
            return 1
        check = "--check" in argv
        paths = generate(Path(argv[1]), Path.cwd(), check)
        for p in paths:
            print(f"{'DRIFT' if check else 'wrote'} {p}")
        return 1 if (check and paths) else 0
    if cmd == "validate" and not errors:
        conns: dict = {}
        try:
            for p in files:
                c = load(p)
                conn = conns.setdefault(c.domain, None) or _connect(c.domain)
                conns[c.domain] = conn
                errors += [f"{p}: {e}" for e in diff_schema(c, fetch_columns(conn, c.object))]
        finally:
            for conn in conns.values():
                if conn:
                    conn.close()
    for e in errors:
        print(f"ERROR {e}")
    print(f"{cmd}: {len(files)} contract(s), {len(errors)} error(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
