"""Live-account fixtures. Every connection disables secondary roles first,
so role-based policies (masking / row access) behave as the role under test."""
import os

import pytest
import snowflake.connector
from cryptography.hazmat.primitives import serialization


def _private_key_der() -> bytes:
    path = os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"]
    with open(path, "rb") as f:
        key = serialization.load_pem_private_key(f.read(), password=None)
    return key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


@pytest.fixture(scope="session")
def _conn():
    conn = snowflake.connector.connect(
        account=f"{os.environ['SNOWFLAKE_ORGANIZATION_NAME']}-{os.environ['SNOWFLAKE_ACCOUNT_NAME']}",
        user=os.environ.get("SNOWFLAKE_USER", "SVC_DEPLOYER"),
        private_key=_private_key_der(),
        warehouse="WH_PLATFORM",
    )
    yield conn
    conn.close()


@pytest.fixture
def sf(_conn):
    """run(sql, role='PLATFORM_ADMIN', warehouse=None) -> list[tuple]"""

    def run(sql: str, role: str = "PLATFORM_ADMIN", warehouse: str | None = None):
        cur = _conn.cursor()
        try:
            cur.execute(f"USE ROLE {role}")
            # always reset: the warehouse must not carry over between tests/roles
            # Domain roles always get their own warehouse (no carry-over between tests); other roles
            # (SECURITYADMIN, capability roles, ...) may lack warehouse USAGE, so leave the session's.
            domain = role.rsplit("_", 1)[0]
            wh = warehouse or (
                f"WH_{domain}" if domain in ("SALES", "CUSTOMER", "MARKETING", "MARKET_INTEL") else None
            )
            if wh:
                cur.execute(f"USE WAREHOUSE {wh}")
            cur.execute("USE SECONDARY ROLES NONE")
            cur.execute(sql)
            return cur.fetchall()
        finally:
            cur.close()

    return run
