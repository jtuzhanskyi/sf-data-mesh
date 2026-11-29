# S3 order-events data product in the Sales domain (external table) — design

Status: implemented (2026-11-29); see plan and ADR 0007. Extends the approved design `2026-11-28-snowflake-data-mesh-design.md`,
which deferred S3 ingestion. Covers interview **Question 4**: *How would you expose S3 data in Snowflake and share
data between domains?* (external tables vs loading; VARIANT for flexible JSON).

## Intent and why
Learning sandbox for a customer interview. We need a real, demonstrable answer to Q4: S3 data exposed in Snowflake
without loading it, kept as VARIANT because JSON shape drifts, then governed and shared across domains the same way
the existing products are. "Real" means a real AWS account and bucket, no simulation.

## Goals
- A **second data product in the existing Sales domain** (no new domain, roles or warehouse): JSON **order events**
  (`order_created`, `payment_captured`, `shipped`, `returned`) from an upstream order-management system landing in S3,
  with deliberately drifting shapes (optional / added fields over time). Existing Sales roles, tags and conventions are reused.
  Events carry `order_id` (joins to Sales `ORDERS`) and `customer_id`.
- Snowflake path: storage integration -> external stage -> external table (`VALUE` as VARIANT, plus a few
  virtual columns for partition pruning, e.g. event date) in `RAW`.
- Governed product: `PRODUCT.SALES_ORDER_EVENTS` (name is the builder's call) secure view that flattens/casts VARIANT to typed columns, with a
  contract YAML, generated quality checks, tier/domain tags, and masking of PII (e.g. `ip_address` / `shipping_email`) through the existing
  `MASK_PII_STRING` convention.
- Cross-domain sharing: Marketing consumes the new PRODUCT view and joins it with `CUSTOMER_PROFILE` / `SALES_DAILY_REVENUE`
  (new `REPORTING` view built only from PRODUCT views, as Task 8 does). Marketing's consumer grants are extended by Terraform.
- AWS infrastructure in Terraform (separate root, own state): bucket, IAM role/policy, bucket event notification for
  auto-refresh. No ClickOps.
- ADR comparing external tables vs loading (cost, latency, features, schema drift, when to use which), written so it can
  be recited in the interview. Smoke tests like the other tasks.

## Non-goals
- Snowpipe / COPY loading (possible later extension, for learning). Keep the S3 prefix layout and RAW naming compatible with it.
- Iceberg tables, streams on external tables, Enterprise-only features (we stay on Standard).
- Real or large data volumes; any cost beyond free-tier-scale S3.

## Anti-goals
- Committing AWS account IDs, ARNs, external IDs or keys to the (public) repo: they go in variables / the env file outside the repo.
- Consumers reading the external table or the VARIANT directly; only PRODUCT secure views are shared.
- A demo that only works once: the two-pass IAM trust handshake must be documented and repeatable.

## Constraints
- Standard edition: external tables, storage integrations and secure views are available; masking/row-access policies are not,
  so masking follows ADR 0003 (functions called inside secure views).
- External tables cannot have streams or standard masking policies and are slower than native tables; this is the trade-off the ADR documents.
- Storage integration is an account-level object: created with `PLATFORM_ADMIN` privileges (needs CREATE INTEGRATION, a human grant like Task 11's CREATE SHARE), granted to
  the Sales engineer role for the stage only.
- Storage integration yields `STORAGE_AWS_IAM_USER_ARN` and `STORAGE_AWS_EXTERNAL_ID` only after creation, so IAM trust is two-pass:
  (1) apply AWS role with a placeholder trust, create integration, (2) re-apply the trust with the returned values.
  Auto-refresh adds a second dependency: the external table's SQS `notification_channel` goes into the bucket notification.
- Existing conventions apply: schemachange migrations per domain, Terraform for infra, contract-driven checks, commits straight to `main`.

## Approaches considered
- **A. External table only (chosen).** Cheapest, shows "access without loading", smallest AWS surface.
- B. Snowpipe auto-ingest only: mirrors Sales, but misses the query-in-place option.
- C. Both side by side: best interview story but more build; deferred. A is designed so Snowpipe can be added on the same bucket later.

## Decisions made with the user
- Real AWS account (user is creating it). Approach A now, Snowpipe maybe later.
- Extend the existing **Sales** domain with another dataset; do not create a new domain.

## My calls (please correct)
- Dataset is Sales **order events**; Marketing is the consumer (assumption confirmed only implicitly).
- Synthetic data via a generator script that uploads JSON lines to `s3://<bucket>/sales/order_events/dt=YYYY-MM-DD/`.
- Terraform `aws` provider in `terraform/aws/` with separate local state (consistent with ADR 0001 option C).
- External table uses `AUTO_REFRESH = TRUE` via S3 -> SQS notification; manual `ALTER EXTERNAL TABLE ... REFRESH` documented as fallback.
- Product has a PII column and `order_id` / `customer_id` to enable joins with Sales and Customer.

## Left to the builder
Object and column names (incl. whether external-table objects live in Sales `RAW` or a dedicated `RAW` sub-area), IAM policy minimum scope, event schema details, contract fields, test list, task breakdown in the plan,
whether the Marketing view is new or extends `NATION_REVENUE_VS_CUSTOMER_BASE`.
