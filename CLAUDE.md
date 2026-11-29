# sf-data-mesh — project context for Claude Code

Learning sandbox: a Snowflake data mesh (Sales + Customer producer domains, Marketing consumer) built for a
customer interview on **2026-11-30**. Everything is deployed from this repo; no ClickOps except `bootstrap/`.

## Read first
1. `docs/superpowers/specs/2026-11-28-snowflake-data-mesh-design.md` — approved design (binding)
2. `docs/superpowers/plans/2026-11-28-snowflake-data-mesh.md` — 12-task plan; see its Status block
3. `docs/architecture/architecture.png` — architecture diagram (source `.excalidraw`)

Execution style chosen: **native** (superpowers:executing-plans), commits go **straight to `main`** (no PRs) for now.
Time-box: Tasks 1–8 must, 9–10 must for Sales, 11–12 optional.

## Current status (2026-11-28)
- **Task 1 complete**: `bootstrap/01_bootstrap.sql` run; `SVC_DEPLOYER` (key-pair) works; 5 bootstrap smoke tests pass.
- **Task 2 complete** (2026-11-28): state backend = **C, local state** (ADR 0001); edition confirmed Enterprise. PLATFORM_DB, schemas, WH_PLATFORM (imported), GOVERNANCE_ADMIN grants applied; plan = No changes; smoke 8/8.
- **Task 3 complete** (2026-11-28): domain module + Sales/Customer/Marketing + sharing.tf applied locally (111+8 resources); plan = No changes; smoke 18/18. Ruling: PRODUCT_RW = USAGE + CREATE VIEW only (PRODUCT holds only views); future-grant resources use the security provider (need MANAGE GRANTS).
- Review of Task 3 fixed: output dependency, Marketing without SAMPLE_READER, consumer warehouse USAGE, REPORTING_R, CREATE DATA METRIC FUNCTION. PUBLIC revoke on sample data done (bootstrap/02, run 2026-11-28). Engineer USAGE on PLATFORM_DB.GOVERNANCE for tag use: done in Task 4. Tags with ALLOWED_VALUES confirmed working on Standard.
- **BLOCKER found 2026-11-28:** `CREATE ROW ACCESS POLICY` and `CREATE DATA METRIC FUNCTION` fail with "Unsupported feature" as PLATFORM_ADMIN, so the account is NOT Enterprise (the tag probe passes on Standard). Tasks 4 (RAP/tag masking), 7, 10 need an Enterprise trial re-registration + bootstrap re-run (see Open decision 2).
- **DECISION 2026-11-28: stay on Standard edition.** Masking/row access policies, DMFs (and likely ACCESS_HISTORY) are unavailable; scope cuts/substitutes to be decided before Task 4 (proposal: tags kept; masking + row filter implemented inside secure views via IS_ROLE_IN_SESSION + a region mapping table; DMFs replaced by contract-driven SQL checks writing a results table; ADRs document what Enterprise would add).
- **Task 4 complete** (2026-11-28, plan `docs/superpowers/plans/2026-11-28-task4-governance-standard.md`, ADR 0003): 5 tags + APPLY grants (Terraform `modules/governance`), `PLATFORM_DB.GOVERNANCE.REGION_ACCESS` + secure functions `MASK_PII_STRING(val, owner_domain)` / `REGION_ALLOWED(region)` (schemachange `migrations/governance`, `R__` scripts), `scripts/deploy_migrations.sh`; smoke 52/52 total (26 in test_04); final review done, deferred minors listed in ADR-adjacent ledger notes (REGION_ALLOWED hardcodes CUSTOMER_ENGINEER, ADR wording on view-owner rights, CUSTOMER_ENGINEER's SELECT on REGION_ACCESS is unnecessary). Ruling: masking/row filter by convention inside PRODUCT secure views (call the functions); Task 7 adds a PII tag-coverage test. Consumers have no direct function/table access (view-owner rights).
- **Task 5 complete** (2026-11-28): `migrations/sales` V1.0.0 (RAW.ORDERS/LINEITEM/LOAD_WATERMARK) + V1.0.1 (`SP_LOAD_NEXT_BATCH`); smoke 55/55 (3 in test_05); redeploy 0 applied. Note: each smoke run advances the Sales watermark by 30 days (TPC-H ends 1998-08, ~79 batches).
- **Task 6 complete** (2026-11-28): `migrations/sales` V1.1.0 (streams, CURATED, mart, backfill) / V1.1.1 (procs) / V1.1.2 (PRODUCT.SALES_DAILY_REVENUE secure view) / V1.1.3 (5 suspended tasks), `scripts/demo_tasks.sh`, ADR 0004; smoke 59/59 (4 in test_06). Demo check done (graph ran, all 5 tasks SUCCEEDED, PIPELINE_RUNS row written, tasks re-suspended).
- **Task 7 complete** (2026-11-28): `migrations/customer` V1.0.0 (RAW + SP_SIMULATE_CUSTOMER_CHANGES) / V1.0.1 (MART_CUSTOMER_PROFILE, SP_MERGE_CUSTOMER) / V1.0.2 (stream + suspended T_MERGE_CUSTOMER) / V1.0.3 (tags) / V1.0.4 (PRODUCT.CUSTOMER_PROFILE masks via MASK_PII_STRING + REGION_ALLOWED); 6 tests in test_07; redeploy 0 applied.
- **Task 8 complete** (2026-11-28): `migrations/marketing` V1.0.0 `REPORTING.NATION_REVENUE_VS_CUSTOMER_BASE` (built only from PRODUCT views; region visibility inherited from CUSTOMER_PROFILE); 6 tests in test_08; smoke 71.
- **Task 9 complete** (2026-11-28): `contracts/{sales,customer}/*.yaml`, `tools/contracts` (lint, validate, schema), `contracts/schema.json`, 12 unit tests in `tests/unit`; CI python job runs unit tests + lint, deploy runs `validate`. Ruling: Sales contract columns are `nullable: true` (secure-view metadata reports all columns nullable; non-null enforced via quality rules). Contract `consumers`/`quality` feed Task 10.
- **Task 10 complete** (2026-11-29, plan `docs/superpowers/plans/2026-11-29-task10-quality-standard.md`, ADR 0005): DMFs and `SNOWFLAKE.CORE.*` confirmed unavailable on this account; contract-generated checks instead (`tools/contracts/generate.py`, `R__quality_checks.sql` per domain, `PLATFORM_DB.MONITORING.DATA_QUALITY`, Sales `T_QUALITY_CHECK`); CI runs `generate --check`; smoke 81/81. Ruling: contract wins on tier (Customer re-tagged SILVER). Demo check done, tasks re-suspended.
- **Task 11 complete** (2026-11-29, ADR 0006): share `SALES_DAILY_REVENUE_SHARE` (`migrations/platform` V1.1.0), org listing (published) `SALES_DAILY_REVENUE_LISTING` from `listings/sales_daily_revenue.yaml` via `scripts/create_listing.py` (human granted CREATE SHARE / CREATE ORGANIZATION LISTING to PLATFORM_ADMIN). Single-account org, so consumption is provider-side only.
- **S3 order events complete** (2026-11-29, plan `docs/superpowers/plans/2026-11-29-s3-order-events.md`, ADR 0007): fresh AWS account via profile `sf-mesh` (env in `~/.snowflake/sf-data-mesh.env`: `AWS_PROFILE`, `TF_VAR_aws_account_id`, `TF_VAR_s3_bucket_name`, `S3_BUCKET_NAME`); `terraform/s3_integration.tf` (SALES_S3_INT) + `terraform/aws/` (bucket, role, SQS notification); `migrations/sales` V1.3.0 (stage + external table) / V1.3.1 (`PRODUCT.SALES_ORDER_EVENTS`); `migrations/marketing` V1.0.1 (`REPORTING.ORDER_EVENTS_BY_NATION`); generator `tools/order_events` + `scripts/upload_order_events.py`; contract generator now one procedure per domain. Runbook `docs/runbooks/s3-order-events.md`. Pushed to `origin/main`, GitHub secret `S3_BUCKET_NAME` set, `ci` + `deploy` green (smoke 102/102). Measured auto-refresh latency ~75–86 s (ADR 0007). Re-upload data (`scripts/upload_order_events.py --day …`) before a demo: the order-events freshness rule is 30 days and CI ignores it. Snowpipe extension is a possible later step.
- **Snowpipe shipments complete** (2026-11-29, plan `docs/superpowers/plans/2026-11-29-snowpipe-shipments.md`, ADR 0008): `sales/shipments/` prefix, `migrations/sales` V1.4.0 (stage, `SHIPMENTS_LANDING`, `SHIPMENTS_PIPE`), `tools/shipments`, `scripts/upload_shipments.py` / `measure_pipe_latency.py`; `terraform/aws` now needs `TF_VAR_snowflake_sqs_arn` (required, same ARN for pipe and external table) + `TF_VAR_bucket_name` + IAM user/external ID vars; pipe latency median 34 s vs ~78 s external table. RAW only (no stream/product).
- **MARKET_INTEL AI signals complete** (2026-11-29, plan `docs/superpowers/plans/2026-11-29-market-intel-ai-signals.md`, ADR 0009): new producer domain; `scripts/fetch_news.py` (Google News RSS, NVDA/AAPL/NFLX, headline-level) -> S3 `market_intel/news/` -> Snowpipe `NEWS_PIPE` -> `RAW.NEWS_ARTICLES` -> incremental DTs `CURATED.NEWS_AI` (the only `AI_COMPLETE` llama3.1-8b step) / `NEWS_SIGNALS` / `NEWS_ALERTS` (BUY/SELL at confidence >= 0.8) -> `PRODUCT.NEWS_SIGNALS` / `NEWS_ALERTS` secure views with a not-advice `DISCLAIMER`; contract `contracts/market_intel/news_signals.yaml` + generated quality checks; `migrations/market_intel` V1.1.0 (DTs) / V1.2.0 (views); latency put -> signal median 47.3 s; backfill HOLD 21 / SELL 5 / BUY 4, 8 alerts all at exactly 0.8 (uncalibrated). Final run: unit 44, smoke 127 passed / 3 skipped with the pipe running; with NEWS_PIPE paused 126 passed / 4 skipped (AWS-gated re-upload test skips), redeploy 0 applied. Demo: `.venv/bin/python scripts/fetch_news.py --per-company 10` then `scripts/demo_market_intel.sh {resume|refresh|suspend|status}`; always suspend after. **Never `CREATE OR REPLACE NEWS_AI`** (re-bills the LLM for every RAW row). The three DTs are left SUSPENDED and NEWS_PIPE is left PAUSED between demos (like SHIPMENTS_PIPE; all processing paused after development to save costs; unpause only for a demo, see runbook). Runbook `docs/runbooks/market-intel-signals.md`.
- **Next: Task 12 (optional)**. Run terraform locally: `export SNOWFLAKE_PRIVATE_KEY="$(cat $SNOWFLAKE_PRIVATE_KEY_PATH)"; terraform -chdir=terraform plan`. Migrations: `source ~/.snowflake/sf-data-mesh.env; scripts/deploy_migrations.sh`. The import {} block for WH_PLATFORM can be removed once convenient.
- Pushed to `origin/main` (2026-11-28); GitHub secrets set; `deploy.yml` green (schemachange runs: 0 applied / 4 skipped on redeploy, smoke 52/52). **Pending (human, ACCOUNTADMIN):** run `bootstrap/03_admin_secondary_roles.sql` so Snowsight demos as `"tuzhanskyi"` don't leak masking via secondary roles.

## Local setup (nothing secret is committed — repo is PUBLIC)
- Python venv: `python3.11 -m venv .venv && .venv/bin/pip install -r requirements.txt` (system python3 is 3.8 — too old)
- Env vars: `source ~/.snowflake/sf-data-mesh.env` (outside the repo; org/account names, user `SVC_DEPLOYER`, key path)
- Private key: `~/.snowflake/keys/svc_deployer.p8` (never commit; `.gitignore` blocks `*.p8/*.pem/*.key`)
- Live tests: `.venv/bin/pytest -m smoke tests/smoke -q`
- Executor ledger lives in git-ignored `.superpowers/sdd/…/progress.md` (may be absent in a new session; this file + `git log` are the record)

## Open decisions (all resolved; see status)
1. **Terraform state backend** — options: (A) HCP Terraform free, state only (needs signup; plan's default),
   (B) encrypted state as GitHub artifact (needs a private repo), (C) local state, apply from laptop, CI does only
   fmt/validate. Recommended: start with C, revisit A/B. If not A, the plan's HCP bits change:
   no `TF_API_TOKEN` / `TF_CLOUD_ORGANIZATION` / `TF_WORKSPACE`; `versions.tf` gets no `cloud {}` block; `ci.yml` drops `plan`;
   `deploy.yml` drops `terraform apply` for C. Record the choice as an ADR (`docs/adr/0001-iac-split.md`).
2. **Edition probe unconfirmed** — run in Snowsight as ACCOUNTADMIN:
   `CREATE DATABASE IF NOT EXISTS EDITION_PROBE; CREATE TAG EDITION_PROBE.PUBLIC.T; DROP DATABASE EDITION_PROBE;`
   If it fails the trial is Standard → tag masking / row access / DMFs impossible → re-register an Enterprise trial and re-run bootstrap.
   Hint it may be Standard: `GRANT APPLY ROW ACCESS POLICY ON ACCOUNT` was rejected as "Unsupported feature".
3. **GitHub secrets/variables** — RESOLVED 2026-11-28 (secrets set, deploy green). Were: secrets `SNOWFLAKE_ORGANIZATION_NAME`, `SNOWFLAKE_ACCOUNT_NAME`,
   `SNOWFLAKE_PRIVATE_KEY`; variable `TF_VAR_admin_user` (+ HCP ones only if option A).

## Rulings & gotchas so far
- Human admin user is **lowercase `tuzhanskyi`** → must be double-quoted in SQL (`"tuzhanskyi"`) and in Terraform grants.
- Dropped `GRANT APPLY ROW ACCESS POLICY ON ACCOUNT` from bootstrap (trial rejects it); Task 4 uses per-policy grants. Re-test in Task 4.
- `SHOW GRANTS TO USER` columns: `created_on, privilege, granted_on, name, role, granted_to, …` — role name is index 3 (when `granted_on = 'ROLE'`).
- Smoke fixture runs `USE SECONDARY ROLES NONE` on every query so masking/row policies behave per-role (plan Review Focus 1).
- `WH_PLATFORM` was created by bootstrap; Task 2 must adopt it with an `import {}` block.
- `~/.snowflake/connections.toml` points at a different (older partner) account — do not use it for this project.
- All tasks are created SUSPENDED (trial credit protection); `RM_ACCOUNT` resource monitor = 20 credits/month.
