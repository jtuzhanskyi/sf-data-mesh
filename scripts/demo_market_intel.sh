#!/usr/bin/env bash
# Usage: scripts/demo_market_intel.sh {resume|refresh|suspend|status}
# Needs: source ~/.snowflake/sf-data-mesh.env (uses SVC_DEPLOYER, key-pair). Runs as MARKET_INTEL_ENGINEER on WH_MARKET_INTEL.
# resume  : resume NEWS_AI -> NEWS_SIGNALS -> NEWS_ALERTS (TARGET_LAG 1 minute: the warehouse and the LLM start running)
# refresh : one manual refresh of the three, in order (works while suspended; only new RAW rows hit the LLM)
# suspend : suspend NEWS_ALERTS -> NEWS_SIGNALS -> NEWS_AI (idempotent)
# status  : scheduling state, refresh mode and last refresh action per dynamic table
# resume/refresh: if any statement fails, all three are suspended again before the script exits non-zero.
# Test hook: DEMO_MI_FAIL_AT=N makes the Nth resume/refresh statement fail (used once to prove the failure path).
# REMEMBER to `suspend` afterwards (credit burn): a resumed NEWS_AI keeps WH_MARKET_INTEL busy every minute.
set -euo pipefail
cmd="${1:?usage: $0 resume|refresh|suspend|status}"
SNOW_PY="${PYTHON:-$(dirname "$0")/../.venv/bin/python}"

"$SNOW_PY" - "$cmd" <<'PY'
import os, sys, snowflake.connector
from cryptography.hazmat.primitives import serialization
cmd = sys.argv[1]
S = "MARKET_INTEL_DB.CURATED"
DTS = ["NEWS_AI", "NEWS_SIGNALS", "NEWS_ALERTS"]          # upstream first
key = serialization.load_pem_private_key(open(os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"], "rb").read(), password=None)
der = key.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
c = snowflake.connector.connect(account=f"{os.environ['SNOWFLAKE_ORGANIZATION_NAME']}-{os.environ['SNOWFLAKE_ACCOUNT_NAME']}",
    user=os.environ.get("SNOWFLAKE_USER", "SVC_DEPLOYER"), private_key=der, warehouse="WH_PLATFORM")
cur = c.cursor()
for s in ["USE ROLE MARKET_INTEL_ENGINEER", "USE WAREHOUSE WH_MARKET_INTEL", "USE SECONDARY ROLES NONE"]:
    cur.execute(s)

FAIL_AT = int(os.environ.get("DEMO_MI_FAIL_AT", "0"))   # test hook only: make the Nth resume/refresh statement fail

def run(stmt):
    cur.execute(stmt); print(stmt, "->", cur.fetchall()[:1], flush=True)

def suspend_all(best_effort=False):                   # reverse order; ALTER ... SUSPEND is idempotent
    for d in reversed(DTS):
        try:
            run(f"ALTER DYNAMIC TABLE {S}.{d} SUSPEND")
        except Exception as e:
            if not best_effort: raise
            print(f"!! could not suspend {d}: {e}", file=sys.stderr, flush=True)

def each(action):                                     # on any failure, suspend all three before re-raising
    try:
        for i, d in enumerate(DTS, 1):
            run(f"ALTER DYNAMIC TABLE {S}.{d}{'_FORCED_FAILURE' if i == FAIL_AT else ''} {action}")
    except BaseException as e:                        # incl. Ctrl-C
        print(f"!! {action} failed ({e!r}); suspending all dynamic tables", file=sys.stderr, flush=True)
        suspend_all(best_effort=True)
        raise

try:
    if cmd == "resume":
        each("RESUME")
        print(">> resumed. REMEMBER: scripts/demo_market_intel.sh suspend")
    elif cmd == "refresh":
        each("REFRESH")
    elif cmd == "suspend":
        suspend_all()
    elif cmd == "status":
        cur.execute(f"SHOW DYNAMIC TABLES IN SCHEMA {S}")
        cols = [d[0] for d in cur.description]
        state = {r[cols.index("name")]: r for r in cur.fetchall()}
        print(f"{'DT':<14}{'SCHEDULING':<12}{'MODE':<13}{'LAST_ACTION':<14}{'LAST_STATE':<12}LAST_REFRESH_END")
        for d in DTS:
            r = state.get(d)
            if r is None:
                print(f"{d:<14}MISSING"); continue
            cur.execute(
                "SELECT REFRESH_ACTION, STATE, REFRESH_END_TIME FROM TABLE(MARKET_INTEL_DB.INFORMATION_SCHEMA."
                f"DYNAMIC_TABLE_REFRESH_HISTORY(NAME => '{S}.{d}')) ORDER BY DATA_TIMESTAMP DESC LIMIT 1")
            h = cur.fetchone() or ("-", "-", "-")
            print(f"{d:<14}{r[cols.index('scheduling_state')]:<12}{r[cols.index('refresh_mode')]:<13}"
                  f"{str(h[0]):<14}{str(h[1]):<12}{h[2]}")
    else:
        print(f"unknown command {cmd}"); sys.exit(2)
finally:
    c.close()
PY
