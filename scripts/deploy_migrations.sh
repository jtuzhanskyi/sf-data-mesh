#!/usr/bin/env bash
# Runs schemachange per target, in fixed order. Terraform must already be applied.
# Env: S3_BUCKET_NAME (Sales order-events stage URL), SNOWFLAKE_ORGANIZATION_NAME, SNOWFLAKE_ACCOUNT_NAME, SNOWFLAKE_PRIVATE_KEY_PATH, [SNOWFLAKE_USER]
set -euo pipefail
cd "$(dirname "$0")/.."

TARGETS="governance:GOVERNANCE_ADMIN:PLATFORM_DB platform:PLATFORM_ADMIN:PLATFORM_DB sales:SALES_ENGINEER:SALES_DB customer:CUSTOMER_ENGINEER:CUSTOMER_DB market_intel:MARKET_INTEL_ENGINEER:MARKET_INTEL_DB marketing:MARKETING_ENGINEER:MARKETING_DB"
SCHEMACHANGE="${SCHEMACHANGE:-$(command -v schemachange || echo .venv/bin/schemachange)}"

for t in $TARGETS; do
  IFS=: read -r name role db <<<"$t"
  dir="migrations/$name"
  [ -d "$dir" ] || { echo "skip $name (no $dir)"; continue; }
  case "$name" in governance|platform) wh=WH_PLATFORM ;; *) wh="WH_$(echo "$name" | tr a-z A-Z)" ;; esac
  upper="$(echo "$name" | tr a-z A-Z)"
  echo "== schemachange: $name as $role on $wh"
  "$SCHEMACHANGE" deploy \
    --root-folder "$dir" \
    --snowflake-account "${SNOWFLAKE_ORGANIZATION_NAME}-${SNOWFLAKE_ACCOUNT_NAME}" \
    --snowflake-user "${SNOWFLAKE_USER:-SVC_DEPLOYER}" \
    --snowflake-authenticator snowflake_jwt \
    --snowflake-private-key-path "${SNOWFLAKE_PRIVATE_KEY_PATH}" \
    --snowflake-role "$role" \
    --snowflake-warehouse "$wh" \
    --vars "{\"s3_bucket\": \"${S3_BUCKET_NAME:-unset}\"}" \
    --change-history-table "$db.SCHEMACHANGE.CHANGE_HISTORY_$upper" \
    --schemachange-create-change-history-table
done
