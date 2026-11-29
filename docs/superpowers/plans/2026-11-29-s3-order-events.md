# S3 order-events data product (external table) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (native, per `CLAUDE.md`) or superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Expose JSON order events in S3 as a second Sales data product (`PRODUCT.SALES_ORDER_EVENTS`) through a storage integration, external stage and external table with VARIANT, and share it with Marketing.

**Architecture:** AWS side (bucket, IAM role, bucket notification) is Terraform in a new root `terraform/aws/`. The Snowflake storage integration is created by the existing root (it needs `PLATFORM_ADMIN`), using a *computed* role ARN, so no placeholder trust is needed: Snowflake apply first, then AWS apply with the integration's returned IAM user and external ID, then a third apply adds the bucket notification to the external table's SQS queue. Objects inside Sales (stage, file format, external table, product view) are schemachange migrations. The existing contract/quality/governance tooling is reused; `generate.py` is fixed to support more than one contract per domain.

**Tech Stack:** Terraform (`snowflakedb/snowflake ~> 2.0`, `hashicorp/aws ~> 5.0`), schemachange, Python 3.11 (`boto3`, `snowflake-connector-python`, pytest), Snowflake Standard edition.

**Spec:** `docs/superpowers/specs/2026-11-29-s3-order-events-design.md` (extends `2026-11-28-snowflake-data-mesh-design.md`).

**Status: COMPLETE (2026-11-29).** S1–S8 done and pushed; final review fixes applied (S3 removal notifications, SQS ARN in env/runbook, freshness gate). Smoke 102/102, deploy green.

## Global Constraints

- Standard edition: no masking/row access policies; masking by `PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(val, 'SALES')` inside the PRODUCT secure view (ADR 0003).
- Repo is PUBLIC: no AWS account ID, ARN, external ID, bucket name or keys committed. They come from env (`TF_VAR_aws_account_id`, `TF_VAR_s3_bucket_name`, `S3_BUCKET_NAME`, standard `AWS_*` creds) kept in `~/.snowflake/sf-data-mesh.env` (outside the repo) and GitHub secrets.
- S3 layout: `s3://<bucket>/sales/order_events/dt=YYYY-MM-DD/*.json` (NDJSON). Keep it compatible with a later Snowpipe.
- Consumers reach data only through PRODUCT secure views; nothing in `SALES_DB.RAW` is readable by Marketing.
- Terraform before migrations; migration order `governance, platform, sales, customer, marketing`; deploy with `source ~/.snowflake/sf-data-mesh.env; scripts/deploy_migrations.sh`. Commits go straight to `main`.
- Names: integration `SALES_S3_INT`; stage `SALES_DB.RAW.ORDER_EVENTS_STAGE`; file format `SALES_DB.RAW.FF_JSON_EVENTS`; external table `SALES_DB.RAW.ORDER_EVENTS_EXT`; product `SALES_DB.PRODUCT.SALES_ORDER_EVENTS`; contract `sales_order_events`.
- Smoke fixture: `sf(sql, role=...)` with `USE SECONDARY ROLES NONE`. Python via `.venv/bin/...`.

## Review Focus

1. **Duplicate delivery** (same `event_id` in two files): the product view returns it once (`DUPLICATE_COUNT` = 0).
2. **Wrong-typed or missing fields** (`amount` as `"12.5x"`, no `customer_id`, no `shipping.carrier`): rows are kept with NULLs (TRY_CAST), never a query error; Marketing's join simply excludes rows without a customer.
3. **Stray files** (`_SUCCESS`, `*.tmp`, other prefixes): ignored by the external table `PATTERN`.
4. **PII**: `SHIPPING_EMAIL` and `IP_ADDRESS` are masked for `MARKETING_ENGINEER`, clear for `SALES_ENGINEER`; consumers cannot read the stage or external table.
5. **Refresh lag**: tests call `ALTER EXTERNAL TABLE ... REFRESH` before asserting, so auto-refresh timing never makes them flaky.

---

## Task S1: Prerequisites and Snowflake storage integration

**Files:**
- Create: `bootstrap/04_storage_integration.sql`, `terraform/s3_integration.tf`
- Modify: `terraform/variables.tf`, `terraform/modules/domain/variables.tf`, `terraform/modules/domain/main.tf` (create_privs), `terraform/domains.tf` (sales module), `bootstrap/README.md`
- Test: `tests/smoke/test_11_s3_order_events.py`

**Interfaces:**
- Produces: Terraform outputs `s3_integration_iam_user_arn`, `s3_integration_external_id`; integration `SALES_S3_INT` with USAGE for `SALES_ENGINEER`; module variable `extra_create_privileges` (list(string), default `[]`); Sales RAW gets `CREATE STAGE, CREATE FILE FORMAT, CREATE EXTERNAL TABLE`.

- [ ] **Step 1 (human): AWS account.** Create the AWS account and an admin IAM user/profile for Terraform; add `AWS_*` creds, `TF_VAR_aws_account_id`, `TF_VAR_s3_bucket_name` (globally unique) and `S3_BUCKET_NAME` to `~/.snowflake/sf-data-mesh.env`. Set a billing alert.
- [ ] **Step 2 (human, ACCOUNTADMIN):** `bootstrap/04_storage_integration.sql` containing `GRANT CREATE INTEGRATION ON ACCOUNT TO ROLE PLATFORM_ADMIN;` (idempotent, commented like `03_`). Mention it in `bootstrap/README.md`. Run it in Snowsight.
- [ ] **Step 3: Write the failing smoke tests** in `test_11_s3_order_events.py`: `test_integration_exists_and_enabled` (`SHOW STORAGE INTEGRATIONS LIKE 'SALES_S3_INT'` as `PLATFORM_ADMIN`: one row, enabled, type `EXTERNAL_STAGE`) and `test_sales_engineer_can_use_integration` (`SHOW GRANTS ON INTEGRATION SALES_S3_INT` contains `USAGE` to `SALES_ENGINEER`).
- [ ] **Step 4: Run** `.venv/bin/pytest -m smoke tests/smoke/test_11_s3_order_events.py -q` → FAIL (no rows).
- [ ] **Step 5: Implement.** Add `variable "aws_account_id"`/`"s3_bucket_name"` (no defaults, `type = string`). In `s3_integration.tf` create the integration with `storage_provider = "S3"`, `storage_aws_role_arn = "arn:aws:iam::${var.aws_account_id}:role/sf-data-mesh-sales-s3"` (computed, role created in Task S2), `storage_allowed_locations = ["s3://${var.s3_bucket_name}/sales/order_events/"]`, provider default (`PLATFORM_ADMIN`); use `snowflake_storage_integration_aws` if `terraform providers schema` shows it, else the deprecated `snowflake_storage_integration`. Grant `USAGE` on it to `module.sales.engineer_role` via `snowflake_grant_privileges_to_account_role` (`security` provider). Output the two `storage_aws_*` attributes (not sensitive, but never printed into the repo). In the domain module add `extra_create_privileges` appended to `local.create_privs`; set `["CREATE STAGE", "CREATE FILE FORMAT", "CREATE EXTERNAL TABLE"]` on the sales module only.
- [ ] **Step 6: Apply and verify.** `terraform -chdir=terraform plan` (review: only new objects + sales RAW/CURATED grants), `apply`, rerun Step 4 → PASS; second `plan` → "No changes".
- [ ] **Step 7: Commit** `feat(s3): storage integration for Sales order events (S1)`.

## Task S2: AWS root (bucket, IAM role) and trust

**Files:**
- Create: `terraform/aws/{versions,variables,main,outputs}.tf`, `docs/runbooks/s3-order-events.md`
- Modify: `.github/workflows/ci.yml` (fmt + `validate` for `terraform/aws`, `-backend=false`)
- Test: `tests/smoke/test_11_s3_order_events.py`

**Interfaces:**
- Consumes: `s3_integration_iam_user_arn`, `s3_integration_external_id` (S1 outputs).
- Produces: bucket `var.bucket_name`, role `sf-data-mesh-sales-s3`; variables `bucket_name`, `snowflake_iam_user_arn`, `snowflake_external_id`, `snowflake_sqs_arn` (default `""`); output `bucket_name`.

- [ ] **Step 1: Write the failing test** `test_stage_can_list_bucket` (added in S4 once the stage exists) is deferred; here verify with `terraform -chdir=terraform/aws validate` failing before the files exist.
- [ ] **Step 2: Implement** `terraform/aws`: provider `aws` (region var, default `eu-central-1`), private bucket (public access block, SSE-S3, no versioning), role whose trust policy allows `var.snowflake_iam_user_arn` to `sts:AssumeRole` with `Condition StringEquals sts:ExternalId = var.snowflake_external_id`, and an inline policy: `s3:GetObject`/`s3:GetObjectVersion` on `arn:aws:s3:::<bucket>/sales/order_events/*`, `s3:ListBucket` on the bucket with `s3:prefix` `sales/order_events/*`. Add `aws_s3_bucket_notification` with a `queue` block only when `var.snowflake_sqs_arn != ""` (events `s3:ObjectCreated:*`, filter prefix `sales/order_events/`), via `count`/`dynamic`.
- [ ] **Step 3: Apply** with values from S1 outputs passed as `TF_VAR_*`; local state in `terraform/aws/` (already gitignored). `terraform validate`, `fmt -check` pass; role and bucket exist (`aws s3 ls s3://$S3_BUCKET_NAME`).
- [ ] **Step 4: Runbook** `docs/runbooks/s3-order-events.md`: ordered apply sequence (S1 apply → S2 apply → migrations → SQS apply), how to re-run it if the integration is recreated (new IAM user/external ID → re-apply AWS trust), troubleshooting (`Access Denied`, external ID mismatch). No real identifiers.
- [ ] **Step 5: Commit** `feat(s3): AWS bucket and IAM role in Terraform (S2)`.

## Task S3: Order-event generator and uploader

**Files:**
- Create: `tools/order_events/__init__.py`, `tools/order_events/generate.py`, `scripts/upload_order_events.py`, `tests/unit/test_order_events.py`
- Modify: `requirements.txt` (`boto3`)

**Interfaces:**
- Produces: `generate_events(orders: list[tuple[int, int]], day: date, seed: int, n: int = 200) -> list[dict]` — `orders` are `(order_key, customer_key)`; `to_ndjson(events: list[dict]) -> str`. CLI: `python scripts/upload_order_events.py --day YYYY-MM-DD [--n 200] [--drift-after YYYY-MM-DD] [--duplicates]` uploads to `s3://$S3_BUCKET_NAME/sales/order_events/dt=<day>/events-<seed>.json`, taking `orders` from `SELECT O_ORDERKEY, O_CUSTKEY FROM SALES_DB.RAW.ORDERS LIMIT 500` as `SALES_ENGINEER`.

- [ ] **Step 1: Write failing unit tests** (`tests/unit/test_order_events.py`): `test_deterministic_for_seed`; `test_event_shape_v1` (keys `event_id, event_type, event_ts, schema_version=1, order_id, customer_id, amount, currency, shipping{email}, ip_address`; `event_type` in `order_created|payment_captured|shipped|returned`); `test_schema_v2_adds_carrier_and_drops_nothing` (`day >= drift_after` → `schema_version == 2`, `shipping.carrier` present); `test_some_events_are_messy` (with `n=200` at least one lacks `customer_id`, at least one has a non-numeric `amount`); `test_ndjson_one_json_per_line`; `test_event_ids_unique_unless_duplicates` (`duplicates=True` repeats ≥1 id).
- [ ] **Step 2: Run** `.venv/bin/pytest tests/unit/test_order_events.py -q` → FAIL (import error).
- [ ] **Step 3: Implement** with `random.Random(seed)`; `event_id` is a UUID built from the RNG (deterministic); messy fractions ~2%; add `duplicates: bool = False` and `schema_version`/`drift_after` parameters to `generate_events` as keyword-only args matching the CLI flags. The uploader uses `boto3` and the connector with the same key-pair auth as `tests/smoke/conftest.py`.
- [ ] **Step 4: Run** unit tests → PASS. Run the uploader for 3 days (one before and two on/after `--drift-after`, one with `--duplicates`) and check `aws s3 ls --recursive`.
- [ ] **Step 5: Commit** `feat(s3): synthetic order-event generator and uploader (S3)`.

## Task S4: Stage and external table

**Files:**
- Create: `migrations/sales/V1.3.0__order_events_external.sql`
- Modify: `scripts/deploy_migrations.sh` (pass `--vars "{\"s3_bucket\": \"${S3_BUCKET_NAME}\"}"` to schemachange), `.github/workflows/deploy.yml` (env `S3_BUCKET_NAME` from a new secret), `tests/smoke/test_11_s3_order_events.py`

**Interfaces:**
- Consumes: `SALES_S3_INT`, bucket data from S3.
- Produces: `ORDER_EVENTS_EXT(EVENT_DATE DATE, VALUE VARIANT)` in `SALES_DB.RAW`, partitioned by `EVENT_DATE`, `AUTO_REFRESH = TRUE`, `PATTERN = '.*[.]json'`.

- [ ] **Step 1: Write failing tests:** `test_stage_lists_uploaded_files` (`LIST @SALES_DB.RAW.ORDER_EVENTS_STAGE` as `SALES_ENGINEER` ≥ 1 file), `test_external_table_exposes_variant` (after `ALTER EXTERNAL TABLE ... REFRESH`, `SELECT COUNT(*), COUNT(VALUE:event_id) FROM ORDER_EVENTS_EXT` equal and > 0), `test_event_date_partition_column` (`EVENT_DATE` is not null and equals the `dt=` folder), `test_stray_files_ignored` (upload `_SUCCESS` under the prefix with boto3, refresh, row count unchanged; delete it after).
- [ ] **Step 2: Run** → FAIL (stage missing).
- [ ] **Step 3: Implement the migration** with `{{ s3_bucket }}`: file format `FF_JSON_EVENTS (TYPE = JSON)`, stage `URL = 's3://{{ s3_bucket }}/sales/order_events/'`, `STORAGE_INTEGRATION = SALES_S3_INT`, external table with virtual column `EVENT_DATE DATE AS TO_DATE(REGEXP_SUBSTR(METADATA$FILENAME, 'dt=([0-9-]+)', 1, 1, 'e', 1))`, `PARTITION_BY (EVENT_DATE)`, `AUTO_REFRESH = TRUE`. Run `scripts/deploy_migrations.sh`; schemachange must be run with the bucket env set.
- [ ] **Step 4: Add the SQS hand-off:** `SHOW EXTERNAL TABLES LIKE 'ORDER_EVENTS_EXT' IN SCHEMA SALES_DB.RAW` → `notification_channel`; apply `terraform/aws` with `TF_VAR_snowflake_sqs_arn` set (not committed). Verify auto-refresh: upload a new file and, without manual refresh, see `SYSTEM$EXTERNAL_TABLE_PIPE_STATUS('SALES_DB.RAW.ORDER_EVENTS_EXT')` show it pending/processed within a few minutes.
- [ ] **Step 5: Run tests → PASS;** add the GitHub secret `S3_BUCKET_NAME`; commit `feat(s3): stage and external table over order events (S4)`.

## Task S5: Contract generator supports several contracts per domain

**Files:**
- Modify: `tools/contracts/generate.py`, `tests/unit/test_generate.py`, `tests/smoke/test_10_quality.py`

**Interfaces:**
- Produces: `render_domain_checks_sql(domain: str, contracts: list[Contract]) -> str` (one `SP_RUN_QUALITY_CHECKS()` with all contracts' inserts, `RETURN '<total> checks'`); `render_checks_sql(c)` stays and delegates with `[c]`.

Why: today `generate()` writes `migrations/<domain>/R__quality_checks.sql` per contract, so a second Sales contract would overwrite the first.

- [ ] **Step 1: Write failing unit tests:** `test_domain_checks_include_every_contract` (a synthetic second Sales contract built with `Contract.model_validate`/`model_copy(update={"name": "other", "object": "SALES_DB.PRODUCT.OTHER"})`: output contains inserts for both product names, total equals the sum of rules, and the string `'<n> checks'`), `test_generate_one_file_per_domain` (`generate(..., check=True)` over a tmp copy of the contracts plus the extra contract yields exactly one `R__quality_checks.sql` per domain).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement:** group contracts by `domain` in `generate()`, sorted by `name`, then call `render_domain_checks_sql`. Regenerate (`python -m tools.contracts generate`); the Sales/Customer outputs must stay byte-identical while there is one contract each (`generate --check` passes).
- [ ] **Step 4: Update `test_10_quality.py`:** the assertion that the procedure's return string equals one contract's rule count must sum the rules over all contracts of the domain; do this after Task S6 adds the second Sales contract.
- [ ] **Step 5: Run** `.venv/bin/pytest tests/unit -q` → PASS; commit `fix(contracts): one quality procedure per domain, not per contract (S5)`.

## Task S6: SALES_ORDER_EVENTS product (view, contract, tags, quality)

**Files:**
- Create: `migrations/sales/V1.3.1__order_events_product.sql`, `contracts/sales/sales_order_events.yaml`
- Modify: `migrations/sales/R__quality_checks.sql` (generated), `migrations/platform/R__contract_registry.sql` (generated), `tests/smoke/test_11_s3_order_events.py`

**Interfaces:**
- Consumes: `ORDER_EVENTS_EXT`; `MASK_PII_STRING`; S5's generator.
- Produces: secure view `SALES_DB.PRODUCT.SALES_ORDER_EVENTS(EVENT_ID TEXT, EVENT_TYPE TEXT, EVENT_TS TIMESTAMP_LTZ, EVENT_DATE DATE, SCHEMA_VERSION NUMBER, ORDER_KEY NUMBER, CUSTOMER_KEY NUMBER, AMOUNT NUMBER, CURRENCY TEXT, CARRIER TEXT, SHIPPING_EMAIL TEXT, IP_ADDRESS TEXT)`; contract `sales_order_events` (tier SILVER, owner `sales-team`, `consumers: [MARKETING]`, `backing_table: SALES_DB.RAW.ORDER_EVENTS_EXT`).

- [ ] **Step 1: Write failing tests:** `test_product_view_typed_columns` (types from `INFORMATION_SCHEMA.COLUMNS` match the contract), `test_view_dedups_events` (`COUNT(*) = COUNT(DISTINCT EVENT_ID)`, with the duplicate file from S3 uploaded), `test_drift_nulls_not_errors` (rows with `SCHEMA_VERSION = 1` have NULL `CARRIER`; rows with `SCHEMA_VERSION = 2` have it), `test_messy_values_become_null` (a bad `amount` row appears with NULL `AMOUNT`), `test_pii_masked_for_marketing` (`MARKETING_ENGINEER` sees masked `SHIPPING_EMAIL`/`IP_ADDRESS`; `SALES_ENGINEER` sees clear text), `test_pii_tag_coverage` (every PII-tagged column of the view is wrapped as `MASK_PII_STRING(<col>, 'SALES')` in `GET_DDL`, same style as `test_07_customer.py`), `test_consumers_cannot_read_raw_or_stage` (`MARKETING_ENGINEER` gets `ProgrammingError` on `SALES_DB.RAW.ORDER_EVENTS_EXT` and `LIST @SALES_DB.RAW.ORDER_EVENTS_STAGE`), `test_product_tags_match_contract` (`PRODUCT_TIER = 'SILVER'`, `DOMAIN = 'SALES'`, `DATA_OWNER = 'sales-team'` on the view).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** Contract YAML in the style of `sales_daily_revenue.yaml`: columns above with `nullable: true`; `SHIPPING_EMAIL` `pii: CONTACT`, `IP_ADDRESS` `pii: IDENTIFIER`; quality: `NULL_COUNT EVENT_ID max 0`, `DUPLICATE_COUNT EVENT_ID max 0`, `ROW_COUNT min 1`, `FRESHNESS EVENT_TS max_seconds 2592000` (synthetic data lands on demand, so 30 days). Migration: `CREATE OR REPLACE SECURE VIEW` selecting from `ORDER_EVENTS_EXT` with `TRY_CAST`/`TRY_TO_TIMESTAMP_LTZ` over `VALUE:...`, `QUALIFY ROW_NUMBER() OVER (PARTITION BY VALUE:event_id::TEXT ORDER BY VALUE:event_ts::TEXT) = 1`, masking `IP_ADDRESS` and `SHIPPING_EMAIL` with `MASK_PII_STRING(..., 'SALES')`; then `ALTER VIEW ... SET TAG` (DOMAIN, DATA_OWNER, PRODUCT_TIER) and `MODIFY COLUMN ... SET TAG PLATFORM_DB.GOVERNANCE.PII` for the two PII columns (the PII fields live inside VARIANT, so tags go on the view, not the external table — a builder call; re-apply tags if the view is ever re-created). Then `python -m tools.contracts lint contracts/ && ... generate`, run `scripts/deploy_migrations.sh` (platform before sales picks up the registry).
- [ ] **Step 4: Run** the new tests plus `.venv/bin/pytest -m smoke tests/smoke -q` and `python -m tools.contracts validate contracts/` → all PASS (fix `test_10_quality.py` per S5 Step 4). Run `CALL SALES_DB.CURATED.SP_RUN_QUALITY_CHECKS()` as `SALES_ENGINEER` and confirm `PLATFORM_DB.MONITORING.DATA_QUALITY` shows no breach for the new product.
- [ ] **Step 5: Commit** `feat(sales): SALES_ORDER_EVENTS product over the S3 external table (S6)`.

## Task S7: Marketing consumes the product across domains

**Files:**
- Create: `migrations/marketing/V1.0.1__order_events_funnel.sql`
- Modify: `tests/smoke/test_08_marketing.py` (or new tests in `test_11_s3_order_events.py`)

**Interfaces:**
- Consumes: `SALES_DB.PRODUCT.SALES_ORDER_EVENTS`, `CUSTOMER_DB.PRODUCT.CUSTOMER_PROFILE` (region filter inherited).
- Produces: view `MARKETING_DB.REPORTING.ORDER_EVENTS_BY_NATION(NATION_NAME TEXT, REGION_NAME TEXT, EVENT_TYPE TEXT, EVENT_COUNT NUMBER, TOTAL_AMOUNT NUMBER)`.

- [ ] **Step 1: Write failing tests:** `test_events_by_nation_is_region_filtered` (rows exist; regions ⊆ {EUROPE, AMERICA} as `MARKETING_ENGINEER`), `test_events_without_customer_are_excluded` (sum of `EVENT_COUNT` ≤ count of product rows with non-null `CUSTOMER_KEY`), `test_marketing_has_no_access_to_s3_objects` (extend `test_consumer_cannot_read_beyond_product` params with `SALES_DB.RAW.ORDER_EVENTS_EXT`).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** an inner join of events to `CUSTOMER_PROFILE` on `CUSTOMER_KEY`, grouped by nation/region/event type; built only from PRODUCT views (like `V1.0.0__reporting.sql`). No Terraform change expected: `PRODUCT_R` already has future/existing view grants and Marketing already holds Sales' `PRODUCT_R`; if the new view is not visible, check those grants first.
- [ ] **Step 4: Deploy and run** the full smoke suite → PASS. Commit `feat(marketing): order events by nation, built from product views (S7)`.

## Task S8: ADR, interview notes, status, final verification

**Files:**
- Create: `docs/adr/0007-s3-external-tables-vs-loading.md`
- Modify: `CLAUDE.md` (status block), `docs/superpowers/specs/2026-11-29-s3-order-events-design.md` (status: implemented), `docs/runbooks/s3-order-events.md`

- [ ] **Step 1: Write ADR 0007** (use the `write-adr` skill): context (Q4); decision (external table for query-in-place, VARIANT for drift, secure view as the governed product, per-domain sharing via PRODUCT only); **comparison table** external table vs `COPY`/Snowpipe (cost, latency/auto-refresh via SQS, performance and pruning via `PARTITION_BY`, features missing on external tables such as streams and native masking, drift handling, when to choose which); what was measured here (e.g., query time external vs. a loaded copy of the same rows, from the Snowsight history); consequences (schema contract lives in the view, PII tags on the view, AWS trust re-apply if the integration is recreated); how Snowpipe would extend it (same bucket/prefix, `RAW` VARIANT table, stream + task).
- [ ] **Step 2: Add a 6-line "How to say it in the interview" section** at the end of the ADR (the five-sentence answer to Q4).
- [ ] **Step 3: Final verification:** `.venv/bin/pytest tests/unit -q`; `.venv/bin/pytest -m smoke tests/smoke -q`; `python -m tools.contracts lint contracts/ && python -m tools.contracts generate --check contracts/`; `terraform -chdir=terraform plan` and `terraform -chdir=terraform/aws plan` both "No changes"; `scripts/deploy_migrations.sh` second run applies 0; confirm no AWS identifiers in `git grep -n -E "[0-9]{12}|arn:aws"` (only the generic pattern `arn:aws:iam::${var...}` and docs placeholders allowed).
- [ ] **Step 4: Update `CLAUDE.md`** status (S1–S8 complete, how to run the AWS applies, the new env vars and GitHub secret) and push to `main`; confirm `deploy.yml` is green.
- [ ] **Step 5: Commit** `docs(s3): ADR 0007, runbook, status (S8)`.
