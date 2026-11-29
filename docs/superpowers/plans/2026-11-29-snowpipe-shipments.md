# Snowpipe shipments (mechanics test) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Ingest a second Sales JSON dataset (shipment events) from S3 with a Snowpipe (AUTO_INGEST) into a RAW landing table, and measure its latency.

**Architecture:** New prefix `sales/shipments/` in the existing bucket. `SALES_S3_INT` and the IAM read policy are widened to it. A stage + native table + pipe are created by a schemachange migration. The pipe's own SQS queue is added as a second bucket notification (prefix-filtered, so it does not overlap the external table's one).

**Tech Stack:** Terraform (snowflake + aws roots), schemachange, boto3, pytest.

**Spec:** `docs/superpowers/specs/2026-11-29-snowpipe-shipments-design.md`

## Global Constraints

- Repo is PUBLIC: no bucket name / ARN / account IDs committed; migrations use `{{ s3_bucket }}`.
- Standard edition; no stream/task/PRODUCT view/contract/Marketing consumer (non-goals).
- Do not disturb `ORDER_EVENTS_EXT` or its notification (`sales/order_events/` filter stays).
- `terraform apply` (both roots) and anything touching AWS needs the user's confirmation first; AWS profile `sf-mesh`, `source ~/.snowflake/sf-data-mesh.env`.
- Commits go straight to `main`; end commit messages with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`.

## Review Focus

- Re-uploading the same file: pipe must not load it twice (COPY load metadata, 14 days) — Task 3 test.
- Non-JSON stray file (`_SUCCESS`) under the prefix: must not break the pipe or add rows — Task 3 test.
- Event with a missing field: still lands as VARIANT (schema-on-read) — Task 3 test.
- Missing `TF_VAR_snowflake_pipe_sqs_arn` on apply would drop the pipe notification — guard in Task 2 + runbook.
- Order-events external table keeps refreshing after the notification change — Task 2 verification.

---

### Task 1: Shipment event generator and upload script

**Files:**
- Create: `tools/shipments/__init__.py`, `tools/shipments/generate.py`, `scripts/upload_shipments.py`
- Test: `tests/unit/test_shipments.py`

**Interfaces:**
- Produces: `generate_shipments(orders: list[tuple[int, int]], day: date, seed: int, n: int = 100) -> list[dict]`; `to_ndjson` re-exported from `tools.order_events.generate`. Event keys: `event_id` (uuid str), `order_id`, `customer_id`, `carrier` (DHL/UPS/FEDEX/DPD), `status` (`label_created|in_transit|delivered|exception`), `shipped_ts` (ISO, on `day`), `delivered_ts` (ISO or `None` unless status is `delivered`), `weight_kg` (float). Every 50th event (offset 7) lacks `carrier`.
- Produces: `scripts/upload_shipments.py --day YYYY-MM-DD [--n N] [--seed S] [--suffix X]` writes `sales/shipments/dt=<day>/shipments-<seed><suffix>.json`; same env and `_orders()` approach as `scripts/upload_order_events.py` (import `_orders` from it rather than copy).

- [ ] **Step 1: Write failing tests** in `tests/unit/test_shipments.py`: `test_deterministic_for_seed` (same seed equal, different seed differs), `test_shape` (all keys present, `shipped_ts` startswith the day, `delivered_ts` is non-None iff status `delivered`), `test_missing_carrier_every_50th` (events at index 7, 57 lack `carrier`; others have it), `test_ndjson_one_line_per_event`.
- [ ] **Step 2: Run** `.venv/bin/pytest tests/unit/test_shipments.py -q`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `tools/shipments/generate.py` (seeded `random.Random`, mirror `tools/order_events/generate.py`) and the upload script.
- [ ] **Step 4: Run** the tests again. Expected: PASS; `.venv/bin/pytest tests/unit -q` all green.
- [ ] **Step 5: Commit** `feat(sales): shipment event generator and upload script`.

### Task 2: AWS + integration plumbing, and Snowflake pipe objects

**Files:**
- Modify: `terraform/s3_integration.tf` (allowed locations add `s3://${var.s3_bucket_name}/sales/shipments/`), `terraform/domains.tf:5` (add `"CREATE PIPE"` to `extra_create_privileges`), `terraform/aws/main.tf` (second prefix in IAM read + ListBucket condition values; second `queue {}` block), `terraform/aws/variables.tf` (`snowflake_pipe_sqs_arn`, default `""`)
- Create: `migrations/sales/V1.4.0__shipments_pipe.sql`
- Test: `tests/smoke/test_12_snowpipe_shipments.py`

**Interfaces:**
- Produces: `SALES_DB.RAW.SHIPMENTS_STAGE` (URL `s3://{{ s3_bucket }}/sales/shipments/`, `STORAGE_INTEGRATION = SALES_S3_INT`, reuses `SALES_DB.RAW.FF_JSON_EVENTS`); table `SALES_DB.RAW.SHIPMENTS_LANDING (VALUE VARIANT, FILE_NAME STRING, FILE_ROW_NUMBER NUMBER, LOADED_AT TIMESTAMP_LTZ DEFAULT CURRENT_TIMESTAMP)`; `SALES_DB.RAW.SHIPMENTS_PIPE` with `AUTO_INGEST = TRUE`, `COPY INTO SHIPMENTS_LANDING (VALUE, FILE_NAME, FILE_ROW_NUMBER) FROM (SELECT $1, METADATA$FILENAME, METADATA$FILE_ROW_NUMBER FROM @SHIPMENTS_STAGE) PATTERN = '.*[.]json'`.
- S3 notification: only `s3:ObjectCreated:*`, `filter_prefix = "sales/shipments/"`, count-guarded on `var.snowflake_pipe_sqs_arn != ""`. Because `aws_s3_bucket_notification` is one resource per bucket, both queues must be `dynamic "queue"` blocks inside the single existing resource (order_events queue keeps `ObjectCreated` + `ObjectRemoved`); the resource's `count` becomes "either ARN set".

- [ ] **Step 1: Write failing smoke tests** (`pytestmark = pytest.mark.smoke`, role `SALES_ENGINEER`): `test_pipe_exists_auto_ingest` (`SHOW PIPES LIKE 'SHIPMENTS_PIPE' IN SCHEMA SALES_DB.RAW`: one row, definition contains `SHIPMENTS_LANDING`, `notification_channel` non-empty), `test_pipe_running` (`SYSTEM$PIPE_STATUS('SALES_DB.RAW.SHIPMENTS_PIPE')` JSON `executionState == "RUNNING"`), `test_landing_table_columns` (`DESC TABLE` shows the four columns).
- [ ] **Step 2: Run** `.venv/bin/pytest -m smoke tests/smoke/test_12_snowpipe_shipments.py -q`. Expected: FAIL (objects missing).
- [ ] **Step 3: Terraform Snowflake root:** edit `s3_integration.tf` and `domains.tf` as above; `terraform -chdir=terraform plan` must show only the integration update and the Sales CREATE PIPE grant. **Ask the user to confirm, then apply.**
- [ ] **Step 4: Write the migration** `V1.4.0__shipments_pipe.sql` (header comment like V1.3.0; use `CREATE OR REPLACE` for stage, `CREATE TABLE IF NOT EXISTS` for the landing table, `CREATE OR REPLACE PIPE`). Run `source ~/.snowflake/sf-data-mesh.env; scripts/deploy_migrations.sh`; expected: sales applies 1, others 0.
- [ ] **Step 5: Wire the pipe queue into S3:** `SHOW PIPES` -> `notification_channel`; export `TF_VAR_snowflake_pipe_sqs_arn` in `~/.snowflake/sf-data-mesh.env` (next to `TF_VAR_snowflake_sqs_arn`). Edit `terraform/aws` as above. `terraform -chdir=terraform/aws plan` must show: IAM policy update, notification update with two queues, no destroys. **Ask the user to confirm, then apply.**
- [ ] **Step 6: Verify** the smoke tests pass, and the existing `tests/smoke/test_11_s3_order_events.py` still passes (Review Focus: order-events notification intact).
- [ ] **Step 7: Commit** `feat(sales): Snowpipe auto-ingest for shipment events`.

### Task 3: Behaviour tests and latency measurement

**Files:**
- Modify: `tests/smoke/test_12_snowpipe_shipments.py`
- Create: `scripts/measure_pipe_latency.py`

**Interfaces:**
- Consumes: `generate_shipments`, `to_ndjson` (Task 1); pipe objects (Task 2); `sf` fixture from `tests/smoke/conftest.py`.
- Produces: `scripts/measure_pipe_latency.py [--runs 5]` prints per-run seconds from `put_object` returning to row count increasing (poll every 2 s, timeout 300 s), plus median/mean.

- [ ] **Step 1: Write tests** (skip if no AWS credentials or `S3_BUCKET_NAME`, same guard as `test_stray_files_ignored`): `test_file_ingested_within_5_min` (upload a unique-day file of 20 events with a fresh seed, poll `SELECT COUNT(*) FROM SHIPMENTS_LANDING WHERE FILE_NAME LIKE '%<key>'` until 20, assert < 300 s; also assert `VALUE:event_id` non-null on all and `LOADED_AT` set), `test_reupload_same_file_not_loaded_twice` (put the same key again, wait 120 s or until `COPY_HISTORY` / `PIPE_STATUS` shows the new notification handled, assert count unchanged), `test_stray_file_ignored` (put `sales/shipments/dt=.../_SUCCESS`, wait, assert no row with that `FILE_NAME`; `SYSTEM$PIPE_STATUS` still RUNNING), `test_missing_field_lands` (rows where `VALUE:carrier IS NULL` exist, count equals the 20/50-rule expectation).
- [ ] **Step 2: Run** them. Expected: PASS once ingestion works; if one fails, debug with `SELECT SYSTEM$PIPE_STATUS(...)` and `INFORMATION_SCHEMA.COPY_HISTORY` before changing code.
- [ ] **Step 3: Implement `measure_pipe_latency.py`** and run it with `--runs 5`; record the numbers.
- [ ] **Step 4: Commit** `test(sales): Snowpipe ingestion behaviour tests and latency script`.

### Task 4: ADR 0008, runbook, status

**Files:**
- Create: `docs/adr/0008-snowpipe-shipments.md` (use the `write-adr` skill for style; context, decision, measured latency vs ~80 s external table, pipe vs external table behaviours observed (load metadata dedupe, stray files, cost note: Snowpipe serverless credits), what is not built)
- Modify: `docs/runbooks/s3-order-events.md` (section for the pipe: `notification_channel`, `TF_VAR_snowflake_pipe_sqs_arn`, upload command, how to check `PIPE_STATUS` / `COPY_HISTORY`), `docs/adr/0007-*.md` ("Snowpipe extension" bullet points to ADR 0008), `CLAUDE.md` (status line + env var)

- [ ] **Step 1:** Write the docs with the measured numbers from Task 3.
- [ ] **Step 2:** Run `.venv/bin/pytest -m smoke tests/smoke -q` and `.venv/bin/pytest tests/unit -q`; expected: all pass (102 + new).
- [ ] **Step 3: Commit** `docs: ADR 0008 Snowpipe shipments, runbook, status`. Push only if the user asks.
