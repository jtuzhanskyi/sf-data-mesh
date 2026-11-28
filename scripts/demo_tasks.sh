#!/usr/bin/env bash
# Usage: scripts/demo_tasks.sh {resume|suspend|run} <DB>.<SCHEMA>.<ROOT_TASK>
# Needs: source ~/.snowflake/sf-data-mesh.env (uses SVC_DEPLOYER, key-pair). Runs as <DOMAIN>_ENGINEER,
# domain derived from the DB name (SALES_DB -> SALES_ENGINEER, WH_SALES).
# resume  : enable all dependents, then the root (children first - SYSTEM$TASK_DEPENDENTS_ENABLE)
# suspend : suspend root, then every task in the root's schema
# run     : resume + EXECUTE TASK on the root. REMEMBER to `suspend` afterwards (credit burn).
set -euo pipefail
cmd="${1:?usage: $0 resume|suspend|run DB.SCHEMA.ROOT}"; root="${2:?root task FQN}"
db="${root%%.*}"; dom="${db%_DB}"; role="${dom}_ENGINEER"; wh="WH_${dom}"
SNOW_PY="${PYTHON:-$(dirname "$0")/../.venv/bin/python}"

sql() {
  "$SNOW_PY" - "$role" "$wh" "$@" <<'PY'
import os, sys, snowflake.connector
from cryptography.hazmat.primitives import serialization
role, wh, *stmts = sys.argv[1:]
key = serialization.load_pem_private_key(open(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], "rb").read(), password=None)
der = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
c = snowflake.connector.connect(account=f"{os.environ['SNOWFLAKE_ORGANIZATION_NAME']}-{os.environ['SNOWFLAKE_ACCOUNT_NAME']}",
    user=os.environ.get("SNOWFLAKE_USER", "SVC_DEPLOYER"), private_key=der, warehouse="WH_PLATFORM")
cur = c.cursor()
for s in [f"USE ROLE {role}", f"USE WAREHOUSE {wh}", "USE SECONDARY ROLES NONE"] + stmts:
    if s.startswith("@SUSPEND_ALL "):   # suspend root, then every task in its schema
        root = s.split()[1]; schema = root.rsplit(".", 1)[0]
        cur.execute(f"ALTER TASK {root} SUSPEND")
        cur.execute(f"SHOW TASKS IN SCHEMA {schema}")
        for r in cur.fetchall():
            if r[10] != "suspended":
                cur.execute(f"ALTER TASK {schema}.{r[1]} SUSPEND"); print("suspended", r[1])
        continue
    cur.execute(s); print(s, "->", cur.fetchall()[:3])
PY
}

case "$cmd" in
  resume)  sql "SELECT SYSTEM\$TASK_DEPENDENTS_ENABLE('$root')" ;;
  suspend) sql "@SUSPEND_ALL $root" ;;
  run)     sql "SELECT SYSTEM\$TASK_DEPENDENTS_ENABLE('$root')" "EXECUTE TASK $root"
           echo ">> graph running. View: Snowsight > Monitoring > Task History. Then: $0 suspend $root" ;;
  *) echo "unknown command $cmd"; exit 2 ;;
esac
