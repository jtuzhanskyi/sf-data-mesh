#!/usr/bin/env python
"""Create/refresh the SALES_DAILY_REVENUE organization listing from listings/sales_daily_revenue.yaml (ADR 0006).
Unpublished by default; pass --publish to publish. Env: as deploy_migrations.sh."""
import os, sys, pathlib, snowflake.connector
from cryptography.hazmat.primitives import serialization

root = pathlib.Path(__file__).resolve().parent.parent
manifest = (root / "listings" / "sales_daily_revenue.yaml").read_text()
opts = "PUBLISH=TRUE" if "--publish" in sys.argv else "PUBLISH=FALSE REVIEW=FALSE"  # publish requires review
key = serialization.load_pem_private_key(open(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], "rb").read(), None)
der = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
cur = snowflake.connector.connect(
    account=f"{os.environ['SNOWFLAKE_ORGANIZATION_NAME']}-{os.environ['SNOWFLAKE_ACCOUNT_NAME']}",
    user=os.environ.get("SNOWFLAKE_USER", "SVC_DEPLOYER"), private_key=der, role="PLATFORM_ADMIN").cursor()
cur.execute("SHOW LISTINGS LIKE 'SALES_DAILY_REVENUE_LISTING'")
if cur.fetchall():
    cur.execute(f"ALTER LISTING SALES_DAILY_REVENUE_LISTING AS $${manifest}$$ {opts}")
else:
    cur.execute("CREATE ORGANIZATION LISTING SALES_DAILY_REVENUE_LISTING SHARE SALES_DAILY_REVENUE_SHARE "
                f"AS $${manifest}$$ {opts}")
print(cur.fetchone()[0])
