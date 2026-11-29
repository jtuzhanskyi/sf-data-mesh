# ADR 0006: Publishing the Sales product via share + organization listing

Status: accepted (2026-11-29)

## Context
Sales' `SALES_DAILY_REVENUE` should be discoverable beyond the producer, like an internal marketplace entry.
The trial org has a single account (`SHOW ORGANIZATION ACCOUNTS` returned nothing) and one system-generated
`INTERNAL` organization profile.

## Decision
- Outbound share `SALES_DAILY_REVENUE_SHARE` holds only `SALES_DB.PRODUCT.SALES_DAILY_REVENUE` (secure view, no tables).
  Created by `migrations/platform/V1.1.0__sales_share.sql` as `PLATFORM_ADMIN`
  (`SALES_ENGINEER` has no `CREATE SHARE`; domains do not self-publish yet).
- Organization listing `SALES_DAILY_REVENUE_LISTING` is defined by `listings/sales_daily_revenue.yaml`
  and created by `scripts/create_listing.py` (no Terraform resource exists). Created **unpublished** by default (`PUBLISH=FALSE REVIEW=FALSE`); publishing requires review, so the script omits `REVIEW=FALSE` for
  `--publish`. Published 2026-11-29.
- Admin prerequisites (human, once): `GRANT CREATE SHARE` and `GRANT CREATE ORGANIZATION LISTING ON ACCOUNT TO ROLE PLATFORM_ADMIN`.

## Consequences / limits
- No second account, so consumption through the listing cannot be demoed end to end. The working equivalent is
  in-account: Marketing reads the PRODUCT view through grants (Task 8).
- The manifest is limited to this region (`ALL` needs auto-fulfillment), and contacts are placeholder URLs.
- Usage-example queries are validated at create time, so they use provider-qualified names.
- Masking/row filtering are inside the secure view and travel with the share.
