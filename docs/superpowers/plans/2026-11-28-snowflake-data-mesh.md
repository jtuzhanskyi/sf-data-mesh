# Snowflake Data Mesh Sandbox Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Snowflake trial account running a small data mesh (Sales + Customer producer domains, Marketing consumer) with layered task-based pipelines, governance, data contracts/DMFs and cross-domain sharing — all deployed from GitHub.

**Architecture:** One-time `bootstrap/` SQL (ACCOUNTADMIN) creates the deployer identity and "capability roles". Terraform (GitHub Actions, HCP state) manages platform objects: roles, databases, schemas, warehouses, database roles, grants, tags, masking policies. schemachange deploys data objects per domain as that domain's `<D>_ENGINEER` role. Pytest smoke tests against the live account prove each phase.

**Tech Stack:** Terraform ≥ 1.6, `snowflakedb/snowflake` provider `~> 2.0`, HCP Terraform (state only, local execution), GitHub Actions, schemachange 4.x, Python 3.11 (pytest, pyyaml, pydantic v2, snowflake-connector-python), Snowflake SQL/Snowflake Scripting.

**Spec:** `docs/superpowers/specs/2026-11-28-snowflake-data-mesh-design.md`

## Status (update when handing over)

**COMPLETE (2026-11-29): Tasks 1–11 done; Task 12 (optional) not built.** S3 extension: `2026-11-29-s3-order-events.md` (complete). History below.

- Tasks 1–4: complete (local state; no HCP/plan/apply in CI; Task 4 was re-planned for Standard edition: `2026-11-28-task4-governance-standard.md`). Tasks 5–8 complete; Task 9 complete; Tasks 10–12: not started. Resume at Task 10 (see `CLAUDE.md` for current rulings and open decisions).

## Global Constraints

- Source data only from `SNOWFLAKE_SAMPLE_DATA.TPCH_SF1`. No S3, no Cortex/AI (deferred).
- Repo is **PUBLIC**: no keys, account identifiers in committed files only via env/secrets. Private key only in GitHub secret `SNOWFLAKE_PRIVATE_KEY` and local `~/.snowflake/keys/`.
- ACCOUNTADMIN is used **only** in `bootstrap/*.sql`, run by hand once. CI never uses it.
- Deployer: user `SVC_DEPLOYER`, `TYPE = SERVICE`, key-pair (JWT) auth, `DEFAULT_SECONDARY_ROLES = ()`.
- Naming: databases `PLATFORM_DB`, `SALES_DB`, `CUSTOMER_DB`, `MARKETING_DB`; warehouses `WH_PLATFORM`, `WH_SALES`, `WH_CUSTOMER`, `WH_MARKETING`; functional roles `<D>_OWNER`, `<D>_ENGINEER`, `<D>_CONSUMER` (D ∈ SALES, CUSTOMER, MARKETING); database roles inside each domain DB: `RAW_RW`, `CURATED_RW`, `PRODUCT_RW`, `PRODUCT_R`.
- Layers per producer DB: schemas `RAW`, `CURATED`, `PRODUCT`, plus `SCHEMACHANGE` (change history). `PRODUCT` contains **only secure views**; backing tables live in `CURATED` (`MART_*`).
- Warehouses: `XSMALL`, `AUTO_SUSPEND = 60`, `INITIALLY_SUSPENDED = TRUE`, `STATEMENT_TIMEOUT_IN_SECONDS = 600`.
- All tasks are created **suspended**; they are resumed only for demos (`scripts/demo_tasks.sh resume|suspend`).
- Terraform always runs before migrations; migrations run in order: `governance, platform, sales, customer, marketing`.
- Time-box (spec §8.1): Tasks 1–8 must; 9–10 must for Sales product only; 11–12 nice-to-have. Stop anywhere with a working state.

## Review Focus

1. **Secondary roles leak into tests and demos** — a session with `DEFAULT_SECONDARY_ROLES=('ALL')` makes `IS_ROLE_IN_SESSION` true for every granted role, so masking/row policies appear broken or bypassed. Expect a consumer session to see masked data. → `SVC_DEPLOYER` set to `()` in Task 1; smoke fixture runs `USE SECONDARY ROLES NONE` (Task 1); masking test in Task 7.
2. **Consumer reaching beyond PRODUCT** — a consumer domain must get "insufficient privileges" on `CURATED`/`RAW`. → negative test in Task 3 (grants) and Task 8 (query).
3. **Re-deploy is not idempotent** — a second merge with no changes must give `terraform plan` "No changes" and schemachange "0 scripts applied". → Task 2 and Task 4 verification steps re-run deploy.
4. **Credit burn from tasks/warehouses** — after any deploy, all tasks must be in `suspended` state. → assertion in Task 6 smoke test.
5. **Secret committed to public repo** — any `*.p8|*.pem|*.key` tracked file must fail CI. → guard step in Task 2 `ci.yml`.

---

## File Structure

```
bootstrap/01_bootstrap.sql            one-time ACCOUNTADMIN script (roles, deployer, capability roles, resource monitor)
bootstrap/README.md                   how to run it + key-pair generation commands
terraform/versions.tf                 terraform/cloud block, provider + aliases
terraform/variables.tf                admin_user, deployer_user
terraform/platform.tf                 PLATFORM_DB + schemas, WH_PLATFORM, platform grants
terraform/domains.tf                  module "sales"/"customer"/"marketing"
terraform/governance.tf               module "governance"
terraform/sharing.tf                  cross-domain PRODUCT_R grants
terraform/modules/domain/{main,variables,outputs}.tf
terraform/modules/governance/{main,variables,outputs}.tf
migrations/governance/                V1.x__ row access policy + mapping (GOVERNANCE_ADMIN)
migrations/platform/                  V1.x__ monitoring/contract registry (PLATFORM_ADMIN)
migrations/sales/ migrations/customer/ migrations/marketing/   V/R scripts (domain ENGINEER)
scripts/deploy_migrations.sh          runs schemachange per target in fixed order
scripts/demo_tasks.sh                 resume/suspend/execute task graphs
contracts/sales/sales_daily_revenue.yaml
contracts/customer/customer_profile.yaml
tools/contracts/{__init__,__main__,model,lint,validate,generate}.py
tests/unit/test_contracts.py          pure-python contract tool tests
tests/smoke/conftest.py               live-account fixtures (marked smoke)
tests/smoke/test_*.py                 one file per phase
.github/workflows/ci.yml              PR checks
.github/workflows/deploy.yml          main deploy
requirements.txt, pytest.ini, README.md
docs/adr/000N-*.md, docs/roadmap.md, docs/interview-map.md
```

---

### Task 1: Bootstrap identity, capability roles, smoke-test harness  ✅ COMPLETE (2026-11-28; open items: step 1 edition probe unconfirmed, step 8 GitHub secrets)

Manual-heavy: the human runs SQL in Snowsight and sets secrets; the agent writes files and verifies.

**Files:**
- Create: `bootstrap/01_bootstrap.sql`, `bootstrap/README.md`, `requirements.txt`, `pytest.ini`, `tests/smoke/conftest.py`, `tests/smoke/test_01_bootstrap.py`

**Interfaces:**
- Produces (Snowflake): roles `PLATFORM_ADMIN` (granted to `SYSADMIN`), `GOVERNANCE_ADMIN` (granted to `SYSADMIN`); capability roles `TASK_OPERATOR` (EXECUTE TASK, EXECUTE MANAGED TASK), `DQ_OPERATOR` (EXECUTE DATA METRIC FUNCTION; `DATABASE ROLE SNOWFLAKE.DATA_METRIC_USER`; `APPLICATION ROLE SNOWFLAKE.DATA_QUALITY_MONITORING_VIEWER`), `SAMPLE_READER` (IMPORTED PRIVILEGES on `SNOWFLAKE_SAMPLE_DATA`); all capability roles granted to `PLATFORM_ADMIN` and `SECURITYADMIN`-grantable. `SVC_DEPLOYER` granted `PLATFORM_ADMIN`, `GOVERNANCE_ADMIN`, `SECURITYADMIN`. Account privileges: `PLATFORM_ADMIN` ← CREATE DATABASE, CREATE WAREHOUSE; `GOVERNANCE_ADMIN` ← APPLY TAG, APPLY MASKING POLICY, APPLY ROW ACCESS POLICY. Account-level resource monitor `RM_ACCOUNT` (CREDIT_QUOTA = 20, MONTHLY, notify 75%, suspend 100%) set on account.
- Produces (Python): fixture `sf` → `run(sql: str, role: str = "PLATFORM_ADMIN") -> list[tuple]`; every connection executes `USE SECONDARY ROLES NONE` first. Env: `SNOWFLAKE_ORGANIZATION_NAME`, `SNOWFLAKE_ACCOUNT_NAME`, `SNOWFLAKE_USER`, `SNOWFLAKE_PRIVATE_KEY_PATH`. Marker `smoke`.

- [ ] **Step 1: Edition probe (human, Snowsight as ACCOUNTADMIN)**

```sql
CREATE DATABASE IF NOT EXISTS EDITION_PROBE; CREATE TAG EDITION_PROBE.PUBLIC.T; DROP DATABASE EDITION_PROBE;
SHOW DATABASES LIKE 'SNOWFLAKE_SAMPLE_DATA';
```
Expected: tag creation succeeds (Enterprise+). If it fails → re-register trial as Enterprise and restart. If sample DB missing → bootstrap creates it `FROM SHARE SFC_SAMPLES.SAMPLE_DATA`. Record org/account name: `SELECT CURRENT_ORGANIZATION_NAME(), CURRENT_ACCOUNT_NAME();`

- [x] **Step 2: Generate key pair (human, local)** — commands go in `bootstrap/README.md`:

```bash
mkdir -p ~/.snowflake/keys && cd ~/.snowflake/keys
openssl genrsa 2048 | openssl pkcs8 -topk8 -inform PEM -out svc_deployer.p8 -nocrypt
openssl rsa -in svc_deployer.p8 -pubout -out svc_deployer.pub
```

- [x] **Step 3: Write the failing smoke test** `tests/smoke/test_01_bootstrap.py`

```python
def test_deployer_identity(sf):
    assert sf("SELECT CURRENT_USER()")[0][0] == "SVC_DEPLOYER"
def test_deployer_has_roles(sf):
    granted = {r[1] for r in sf("SHOW GRANTS TO USER SVC_DEPLOYER", role="SECURITYADMIN")}
    assert {"PLATFORM_ADMIN", "GOVERNANCE_ADMIN", "SECURITYADMIN"} <= granted
def test_capability_roles_exist(sf):
    names = {r[1] for r in sf("SHOW ROLES")}
    assert {"TASK_OPERATOR", "DQ_OPERATOR", "SAMPLE_READER"} <= names
def test_sample_data_readable(sf):
    assert sf("SELECT COUNT(*) FROM SNOWFLAKE_SAMPLE_DATA.TPCH_SF1.REGION", role="SAMPLE_READER")[0][0] == 5
def test_secondary_roles_disabled(sf):
    assert sf("SELECT CURRENT_SECONDARY_ROLES()")[0][0] in ('{"roles":"","value":""}', "")
```
(Last assertion: adapt to the exact JSON the account returns; intent = no secondary roles active.)

- [x] **Step 4: Run to verify it fails** — `pytest -m smoke tests/smoke/test_01_bootstrap.py` → FAIL (auth error: user does not exist).

- [x] **Step 5: Write `bootstrap/01_bootstrap.sql`** implementing every object in Interfaces. Idempotent (`CREATE ... IF NOT EXISTS`, `CREATE OR REPLACE` only for the monitor). `SVC_DEPLOYER`: `TYPE=SERVICE, DEFAULT_ROLE=PLATFORM_ADMIN, DEFAULT_WAREHOUSE=WH_PLATFORM, DEFAULT_SECONDARY_ROLES=(), RSA_PUBLIC_KEY='<paste>'` (placeholder in repo; human pastes value at run time, never commits it). Also grant `PLATFORM_ADMIN`, `GOVERNANCE_ADMIN` and capability roles to the human admin user. Bootstrap also creates `WH_PLATFORM` (XSMALL, auto-suspend 60, owned by `PLATFORM_ADMIN`) because the deployer's default warehouse must exist; Terraform adopts it with an `import {}` block in Task 2.

- [x] **Step 6: Human runs the script in Snowsight as ACCOUNTADMIN.**

- [x] **Step 7: Run tests** — export env vars, `pip install -r requirements.txt`, `pytest -m smoke tests/smoke/test_01_bootstrap.py` → PASS.

- [ ] **Step 8: HCP + GitHub setup (human)** — HCP org + workspace `sf-data-mesh-sandbox`, execution mode **Local**; user API token. GitHub secrets: `SNOWFLAKE_ORGANIZATION_NAME`, `SNOWFLAKE_ACCOUNT_NAME`, `SNOWFLAKE_PRIVATE_KEY`, `TF_API_TOKEN`; GitHub variables: `TF_CLOUD_ORGANIZATION`, `TF_WORKSPACE`, `TF_VAR_admin_user`.

- [x] **Step 9: Commit** — `git add bootstrap requirements.txt pytest.ini tests/smoke && git commit -m "feat: bootstrap deployer identity and smoke harness"`

---

### Task 2: Terraform foundation, platform objects, CI/CD  ✅ COMPLETE (2026-11-28; local state, ADR 0001)

**Files:**
- Create: `terraform/versions.tf`, `terraform/variables.tf`, `terraform/platform.tf`, `.github/workflows/ci.yml`, `.github/workflows/deploy.yml`, `tests/smoke/test_02_platform.py`

**Interfaces:**
- Consumes: Task 1 roles, env/secrets.
- Produces: providers — default (role `PLATFORM_ADMIN`), `snowflake.security` (role `SECURITYADMIN`), `snowflake.governance` (role `GOVERNANCE_ADMIN`); all `authenticator = "SNOWFLAKE_JWT"`, `private_key = file(var.private_key_path)` or env `SNOWFLAKE_PRIVATE_KEY`. Variables `admin_user` (string), `deployer_user` (default `"SVC_DEPLOYER"`). `PLATFORM_DB` with schemas `GOVERNANCE`, `CONTRACTS`, `MONITORING`, `SCHEMACHANGE`; `WH_PLATFORM`. `GOVERNANCE_ADMIN` ← USAGE on `PLATFORM_DB`, ALL on schema `GOVERNANCE` (CREATE TAG, CREATE MASKING POLICY, CREATE ROW ACCESS POLICY, CREATE TABLE), USAGE on `WH_PLATFORM`.
- Workflows: `ci.yml` (pull_request) jobs `secrets-guard`, `terraform` (fmt -check, init, validate, plan → `$GITHUB_STEP_SUMMARY`), `python` (pytest tests/unit, contracts lint — skipped until Task 9 exists). `deploy.yml` (push to main + workflow_dispatch): `terraform apply -auto-approve` → `scripts/deploy_migrations.sh` (added Task 4) → `pytest -m smoke`.

- [ ] **Step 1: Failing smoke test** `tests/smoke/test_02_platform.py`: `PLATFORM_DB` schemas == {GOVERNANCE, CONTRACTS, MONITORING, SCHEMACHANGE, PUBLIC, INFORMATION_SCHEMA}; `SHOW WAREHOUSES LIKE 'WH_PLATFORM'` size `X-Small`, auto_suspend `60`; `GOVERNANCE_ADMIN` can `USE SCHEMA PLATFORM_DB.GOVERNANCE`.
- [ ] **Step 2: Run** → FAIL (database does not exist).
- [ ] **Step 3: Write Terraform** per Interfaces. `cloud {}` block empty (org/workspace from `TF_CLOUD_ORGANIZATION`/`TF_WORKSPACE`). Set `preview_features_enabled` only for resources `terraform validate` reports as preview. Adopt `WH_PLATFORM` (created by bootstrap) with an `import {}` block.
- [ ] **Step 4: Local apply** — `terraform -chdir=terraform init && terraform -chdir=terraform plan && terraform -chdir=terraform apply` → creates objects. Re-run `plan` → "No changes." (Review Focus 3).
- [ ] **Step 5: Run smoke test** → PASS.
- [ ] **Step 6: Write workflows.** `secrets-guard` step: `! git ls-files | grep -E '\.(p8|pem|key)$'`. Key written in runner: `echo "$SNOWFLAKE_PRIVATE_KEY" > $RUNNER_TEMP/k.p8`. Pin actions: `actions/checkout@v4`, `hashicorp/setup-terraform@v3` (`cli_config_credentials_token: ${{ secrets.TF_API_TOKEN }}`), `actions/setup-python@v5`.
- [ ] **Step 7: Commit on branch `feat/terraform-foundation`, push, open PR** → `ci.yml` green, plan shows "No changes". Merge → `deploy.yml` green.

---

### Task 3: Domain module (Sales, Customer, Marketing) + cross-domain grants  ✅ COMPLETE (2026-11-28; ADR 0002)

**Files:**
- Create: `terraform/modules/domain/{main,variables,outputs}.tf`, `terraform/domains.tf`, `terraform/sharing.tf`, `tests/smoke/test_03_domains.py`

**Interfaces:**
- Module inputs: `name` (e.g. `"SALES"`), `layers` (list, default `["RAW","CURATED","PRODUCT"]`; Marketing passes `["WORK","REPORTING"]`), `admin_user`, `deployer_user`, `capability_roles` (list, default `["TASK_OPERATOR","DQ_OPERATOR","SAMPLE_READER"]`). Providers passed: `snowflake`, `snowflake.security`.
- Module creates: DB `<name>_DB`; layer schemas + `SCHEMACHANGE`; warehouse `WH_<name>`; account roles `<name>_OWNER` → `PLATFORM_ADMIN`, `<name>_ENGINEER` → `<name>_OWNER`, `<name>_CONSUMER` → `<name>_ENGINEER`; database roles `<LAYER>_RW` per layer (USAGE schema; CREATE TABLE/VIEW/STREAM/TASK/PROCEDURE/FUNCTION; future SELECT/INSERT/UPDATE/DELETE/TRUNCATE on tables) granted to ENGINEER; `PRODUCT_R` (USAGE DB, USAGE schema PRODUCT, SELECT on all + future views in PRODUCT) granted to CONSUMER; ENGINEER ← ALL on schema `SCHEMACHANGE`, USAGE + OPERATE on warehouse, capability roles; ENGINEER granted to `deployer_user`; OWNER granted to `admin_user`.
- Outputs: `database_name`, `product_reader_role` (fully-qualified `"<name>_DB"."PRODUCT_R"`), `engineer_role`, `consumer_role`.
- `sharing.tf`: `module.sales.product_reader_role` and `module.customer.product_reader_role` granted to `MARKETING_ENGINEER`.

- [ ] **Step 1: Failing smoke test** `test_03_domains.py`:
  - `SALES_DB`, `CUSTOMER_DB` have schemas RAW, CURATED, PRODUCT, SCHEMACHANGE; `MARKETING_DB` has WORK, REPORTING, SCHEMACHANGE.
  - `SHOW GRANTS OF ROLE SALES_ENGINEER` includes grantee role `SALES_OWNER`; `SHOW GRANTS OF ROLE SALES_OWNER` includes `PLATFORM_ADMIN`.
  - As `MARKETING_ENGINEER`: `USE SCHEMA SALES_DB.PRODUCT` succeeds; `USE SCHEMA SALES_DB.CURATED` raises `ProgrammingError` (Review Focus 2).
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement module + root calls + sharing.tf.**
- [ ] **Step 4: `terraform plan` locally**, review the role graph, then PR → CI → merge → deploy.
- [ ] **Step 5: Smoke test** → PASS. Second plan → "No changes."
- [ ] **Step 6: ADR note** `docs/adr/0002-rbac-functional-and-database-roles.md` (5–10 bullets: why database roles for access, why functional hierarchy, why PRODUCT_R is the only cross-domain grant). Commit with the task.

---

### Task 4: Governance — tags, tag-based masking, row access policy  ✅ COMPLETE (2026-11-28) — SUPERSEDED by `2026-11-28-task4-governance-standard.md` (Standard edition: functions instead of policies; ADR 0003). The text below is the original Enterprise design, kept for reference.

**Files:**
- Create: `terraform/modules/governance/{main,variables,outputs}.tf`, `terraform/governance.tf`, `migrations/governance/V1.0.0__region_access.sql`, `tests/smoke/test_04_governance.py`

**Interfaces:**
- Tags in `PLATFORM_DB.GOVERNANCE` (owned by `GOVERNANCE_ADMIN`): `DOMAIN` (allowed `SALES, CUSTOMER, MARKETING`), `DATA_OWNER`, `PII` (allowed `NONE, CONTACT, IDENTIFIER`), `SENSITIVITY` (allowed `PUBLIC, INTERNAL, CONFIDENTIAL`), `PRODUCT_TIER` (allowed `GOLD, SILVER, BRONZE`).
- Masking policy `PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(val STRING) RETURNS STRING`: return `val` when `IS_ROLE_IN_SESSION(SYSTEM$GET_TAG_ON_CURRENT_COLUMN('PLATFORM_DB.GOVERNANCE.DOMAIN') || '_ENGINEER')`, else `'***MASKED***'`. Fallback if dynamic role arg is rejected: explicit `IS_ROLE_IN_SESSION('CUSTOMER_ENGINEER') OR IS_ROLE_IN_SESSION('SALES_ENGINEER')`. Attached to tag `PII`.
- APPLY on each tag granted to all `<D>_ENGINEER` roles.
- Migration (as `GOVERNANCE_ADMIN`): table `PLATFORM_DB.GOVERNANCE.REGION_ACCESS(ROLE_NAME STRING, REGION_NAME STRING)` with rows `('MARKETING_ENGINEER','EUROPE'), ('MARKETING_ENGINEER','AMERICA'), ('CUSTOMER_CONSUMER','EUROPE')`; row access policy `PLATFORM_DB.GOVERNANCE.RAP_REGION(region STRING) RETURNS BOOLEAN`: true if `IS_ROLE_IN_SESSION('CUSTOMER_ENGINEER')` or exists mapping row with `IS_ROLE_IN_SESSION(ROLE_NAME) AND REGION_NAME = region`. `GRANT APPLY ON ROW ACCESS POLICY ... TO ROLE CUSTOMER_ENGINEER`.
- `scripts/deploy_migrations.sh` (created here, extended later): `TARGETS="governance:GOVERNANCE_ADMIN:PLATFORM_DB platform:PLATFORM_ADMIN:PLATFORM_DB sales:SALES_ENGINEER:SALES_DB customer:CUSTOMER_ENGINEER:CUSTOMER_DB marketing:MARKETING_ENGINEER:MARKETING_DB"`; for each existing `migrations/<t>` dir runs `schemachange deploy` with root folder, role, warehouse (`WH_PLATFORM` or `WH_<D>`), change history table `<DB>.SCHEMACHANGE.CHANGE_HISTORY_<T>`, create-change-history-table. Verify exact CLI flags with `schemachange deploy --help` for the pinned version.

- [ ] **Step 1: Failing smoke test**: 5 tags exist with allowed values; `SELECT * FROM TABLE(PLATFORM_DB.INFORMATION_SCHEMA.POLICY_REFERENCES(REF_ENTITY_NAME => 'PLATFORM_DB.GOVERNANCE.PII', REF_ENTITY_DOMAIN => 'TAG'))` returns `MASK_PII_STRING`; `SHOW ROW ACCESS POLICIES IN SCHEMA PLATFORM_DB.GOVERNANCE` has `RAP_REGION`; `REGION_ACCESS` has 3 rows.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** module (governance provider alias), migration, script; add `scripts/deploy_migrations.sh` call to `deploy.yml` and `schemachange` to `requirements.txt`.
- [ ] **Step 4: PR → merge → deploy**, then smoke → PASS. Re-run deploy workflow → schemachange reports nothing applied.
- [ ] **Step 5: Commit** (ADR `0003-federated-governance.md`: central policy owners, domains apply tags).

---

### Task 5: Sales RAW layer + incremental-load simulation  ✅ COMPLETE (2026-11-28)

**Files:**
- Create: `migrations/sales/V1.0.0__raw_tables.sql`, `migrations/sales/V1.0.1__sp_load_next_batch.sql`, `tests/smoke/test_05_sales_raw.py`

**Interfaces:**
- `SALES_DB.RAW.ORDERS` = TPC-H ORDERS columns + `_LOADED_AT TIMESTAMP_LTZ`, `_BATCH_ID STRING`; `SALES_DB.RAW.LINEITEM` same pattern; `SALES_DB.RAW.LOAD_WATERMARK(SOURCE STRING, LAST_DATE DATE)` seeded `('ORDERS', '1991-12-31')`.
- `SALES_DB.RAW.SP_LOAD_NEXT_BATCH(DAYS INT DEFAULT 30) RETURNS VARIANT` (Snowflake Scripting, EXECUTE AS OWNER): inserts ORDERS with `O_ORDERDATE` in `(LAST_DATE, LAST_DATE + DAYS]` and their LINEITEMs with a new `_BATCH_ID = UUID_STRING()`, advances watermark, returns `{batch_id, orders, lineitems}`. Idempotent per window (watermark guards double-loads).

- [ ] **Step 1: Failing smoke test**: record watermark `w0`; `CALL SALES_DB.RAW.SP_LOAD_NEXT_BATCH(30)` as `SALES_ENGINEER`; assert returned `orders > 0`, watermark == `w0 + 30`, `COUNT(DISTINCT _BATCH_ID)` increased by 1, every loaded LINEITEM has a matching ORDER.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** migrations.
- [ ] **Step 4: PR → merge → deploy → smoke PASS.**
- [ ] **Step 5: Commit.**

---

### Task 6: Sales transformations — stream, CURATED, mart, PRODUCT view, task graph

**Files:**
- Create: `migrations/sales/V1.1.0__curated.sql`, `V1.1.1__procs.sql`, `V1.1.2__product_view.sql`, `V1.1.3__task_graph.sql`, `scripts/demo_tasks.sh`, `tests/smoke/test_06_sales_transform.py`

**Interfaces:**
- Streams: `SALES_DB.RAW.ORDERS_STREAM`, `SALES_DB.RAW.LINEITEM_STREAM` (APPEND_ONLY = TRUE).
- CURATED: `ORDERS(ORDER_KEY PK, CUSTOMER_KEY, ORDER_STATUS, TOTAL_PRICE NUMBER(12,2), ORDER_DATE DATE, ORDER_PRIORITY, _UPDATED_AT)`, `LINEITEM(ORDER_KEY, LINE_NUMBER, EXTENDED_PRICE, DISCOUNT, TAX, NET_REVENUE = EXTENDED_PRICE*(1-DISCOUNT), SHIP_DATE, _UPDATED_AT)`, `MART_DAILY_REVENUE(ORDER_DATE, NATION_KEY, ORDER_PRIORITY, ORDER_COUNT, NET_REVENUE NUMBER(18,2), _BUILT_AT)` (NATION_KEY via `SNOWFLAKE_SAMPLE_DATA.TPCH_SF1.CUSTOMER` lookup — Sales' own reference copy `CURATED.CUSTOMER_NATION_REF` loaded once), `PIPELINE_RUNS(RUN_ID, TASK_NAME, STATUS, STARTED_AT, FINISHED_AT, DETAILS VARIANT)`.
- Procs (all `RETURNS VARIANT`): `CURATED.SP_MERGE_CURATED()` (MERGE from both streams, dedupe on key with `QUALIFY ROW_NUMBER()`), `CURATED.SP_BUILD_MART()` (`INSERT OVERWRITE`).
- PRODUCT: `SALES_DB.PRODUCT.SALES_DAILY_REVENUE` = `SECURE VIEW` over `MART_DAILY_REVENUE` (all columns except `_BUILT_AT`, which is exposed as `LAST_REFRESHED_AT`).
- Task graph (warehouse `WH_SALES`, all created then left SUSPENDED): `SALES_DB.CURATED.T_ROOT` (`SCHEDULE = 'USING CRON 0 */6 * * * UTC'`) → `T_LOAD_RAW` (`CALL RAW.SP_LOAD_NEXT_BATCH(30)`) → `T_MERGE_CURATED` → `T_BUILD_MART`; finalizer `T_FINALIZE` writes to `PIPELINE_RUNS` using `SYSTEM$TASK_RUNTIME_INFO`. Children resumed via `SYSTEM$TASK_DEPENDENTS_ENABLE` only in `demo_tasks.sh resume`.
- `scripts/demo_tasks.sh {resume|suspend|run} <DB>.<SCHEMA>.<ROOT>`; `run` = `EXECUTE TASK` (works on suspended root? no → script resumes children, executes root, documents to suspend after).

- [ ] **Step 1: Failing smoke test**: call `SP_LOAD_NEXT_BATCH`, `SP_MERGE_CURATED`, `SP_BUILD_MART` in order as `SALES_ENGINEER`; assert `CURATED.ORDERS` row count == distinct `ORDER_KEY` count (no dupes); `SALES_DAILY_REVENUE` has rows and `MIN(NET_REVENUE) >= 0`; streams empty after merge (`SYSTEM$STREAM_HAS_DATA` false); `SHOW TASKS IN DATABASE SALES_DB` → 5 tasks, all `state = 'suspended'` (Review Focus 4); `T_BUILD_MART` predecessors include `T_MERGE_CURATED`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** migrations + script.
- [ ] **Step 4: PR → merge → deploy → smoke PASS.**
- [ ] **Step 5: Demo check (human)**: `scripts/demo_tasks.sh run SALES_DB.CURATED.T_ROOT`, view graph in Snowsight (Monitoring → Task History), then `suspend`.
- [ ] **Step 6: Commit** (ADR `0004-tasks-vs-dynamic-tables.md`: why tasks here, when dynamic tables would win, the "not yet enabled for users" governance angle via `EXECUTE TASK` capability role).

---

### Task 7: Customer domain — stream-triggered task, PII tags, masking, row access  ✅ COMPLETE (2026-11-28)

**Files:**
- Create: `migrations/customer/V1.0.0__raw.sql`, `V1.0.1__curated_and_mart.sql`, `V1.0.2__stream_task.sql`, `V1.0.3__governance_apply.sql`, `V1.0.4__product_view.sql`, `tests/smoke/test_07_customer.py`

**Interfaces:**
- RAW: `CUSTOMER`, `NATION`, `REGION` (initial full load inside migration) + `_LOADED_AT`; proc `RAW.SP_SIMULATE_CUSTOMER_CHANGES(N INT DEFAULT 50) RETURNS VARIANT` re-inserts N random customers with modified `C_MKTSEGMENT`/`C_PHONE`.
- Stream `RAW.CUSTOMER_STREAM` (append-only). Task `CURATED.T_MERGE_CUSTOMER`: `WAREHOUSE = WH_CUSTOMER, SCHEDULE = '5 MINUTE', WHEN SYSTEM$STREAM_HAS_DATA('CUSTOMER_DB.RAW.CUSTOMER_STREAM')`, body `CALL CURATED.SP_MERGE_CUSTOMER()`; left SUSPENDED.
- `CURATED.MART_CUSTOMER_PROFILE(CUSTOMER_KEY, CUSTOMER_NAME, PHONE, ADDRESS, MARKET_SEGMENT, NATION_KEY, NATION_NAME, REGION_NAME, ACCOUNT_BALANCE, _UPDATED_AT)`.
- Tags: table `DOMAIN='CUSTOMER'`, `DATA_OWNER='customer-team'`, `PRODUCT_TIER='GOLD'`; columns `PHONE`, `ADDRESS` → `PII='CONTACT'`, `DOMAIN='CUSTOMER'`; `CUSTOMER_NAME` → `PII='IDENTIFIER'`.
- `ALTER TABLE ... ADD ROW ACCESS POLICY PLATFORM_DB.GOVERNANCE.RAP_REGION ON (REGION_NAME)`.
- PRODUCT: `CUSTOMER_DB.PRODUCT.CUSTOMER_PROFILE` secure view.

- [ ] **Step 1: Failing smoke test**:
  - as `CUSTOMER_ENGINEER`: `PHONE` not `'***MASKED***'`; 5 distinct regions.
  - as `MARKETING_ENGINEER`: every `PHONE = '***MASKED***'`; `SELECT DISTINCT REGION_NAME` == `{'EUROPE','AMERICA'}` (Review Focus 1).
  - `CALL SP_SIMULATE_CUSTOMER_CHANGES(50)` → stream has data; `CALL CURATED.SP_MERGE_CUSTOMER()` → stream empty; mart row count unchanged (150000).
  - `T_MERGE_CUSTOMER` state `suspended`, `condition` contains `STREAM_HAS_DATA`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement.** *(Standard-edition amendment, see Task 4 plan)* — no masking/row access policies: `V1.0.3__governance_apply.sql` applies **tags only**; the PRODUCT view `CUSTOMER_DB.PRODUCT.CUSTOMER_PROFILE` wraps `PHONE`, `ADDRESS`, `CUSTOMER_NAME` in `PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(col,'CUSTOMER')` and filters `WHERE PLATFORM_DB.GOVERNANCE.REGION_ALLOWED(REGION_NAME)`. Add `test_pii_tag_coverage`: every column of `MART_CUSTOMER_PROFILE` whose `PII` tag ≠ `NONE` (from `INFORMATION_SCHEMA.TAG_REFERENCES_ALL_COLUMNS`) is wrapped in `MASK_PII_STRING` in `GET_DDL('VIEW','CUSTOMER_DB.PRODUCT.CUSTOMER_PROFILE')`. Skip the `ADD ROW ACCESS POLICY` interface line.
- [ ] **Step 4: PR → merge → deploy → smoke PASS.**
- [ ] **Step 5: Commit.**

---

### Task 8: Marketing consumer view  ✅ COMPLETE (2026-11-28)

**Files:**
- Create: `migrations/marketing/V1.0.0__reporting.sql`, `tests/smoke/test_08_marketing.py`

**Interfaces:**
- `MARKETING_DB.REPORTING.NATION_REVENUE_VS_CUSTOMER_BASE` (view, owner `MARKETING_ENGINEER`): per `NATION_NAME`, `REGION_NAME`: `SUM(NET_REVENUE)` from `SALES_DB.PRODUCT.SALES_DAILY_REVENUE` joined (via `NATION_KEY` ↔ nation from customer product) with customer count and top `MARKET_SEGMENT` from `CUSTOMER_DB.PRODUCT.CUSTOMER_PROFILE`.

- [ ] **Step 1: Failing smoke test**: as `MARKETING_ENGINEER` the view returns rows only for EUROPE/AMERICA nations; `SELECT 1 FROM SALES_DB.CURATED.MART_DAILY_REVENUE` raises `ProgrammingError` (Review Focus 2).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement. Step 4: PR → merge → deploy → PASS. Step 5: Commit.**

---

### Task 9: Data contracts + contract tool (lint, validate)

**Files:**
- Create: `contracts/sales/sales_daily_revenue.yaml`, `contracts/customer/customer_profile.yaml`, `tools/contracts/{__init__,__main__,model,lint,validate}.py`, `tests/unit/test_contracts.py`, `contracts/schema.json` (generated from the pydantic model)
- Modify: `.github/workflows/ci.yml` (enable `python` job), `.github/workflows/deploy.yml` (add `python -m tools.contracts validate contracts/` after smoke)

**Interfaces:**
- YAML shape:
  ```yaml
  apiVersion: v1
  kind: DataProduct
  name: sales_daily_revenue
  domain: SALES
  owner: sales-team
  version: 1.0.0
  description: ...
  object: SALES_DB.PRODUCT.SALES_DAILY_REVENUE
  backing_table: SALES_DB.CURATED.MART_DAILY_REVENUE
  sla: { freshness_hours: 24 }
  tier: GOLD
  columns:
    - { name: ORDER_DATE, type: DATE, nullable: false, pii: NONE }
    - ...
  quality:
    - { metric: NULL_COUNT, column: ORDER_DATE, max: 0 }
    - { metric: DUPLICATE_COUNT, columns: [ORDER_DATE, NATION_KEY, ORDER_PRIORITY], max: 0 }
    - { metric: FRESHNESS, column: LAST_REFRESHED_AT, max_seconds: 86400 }
    - { metric: ROW_COUNT, min: 1 }
    - { metric: NEGATIVE_REVENUE_COUNT, column: NET_REVENUE, max: 0, custom: true }
  consumers: [MARKETING]
  ```
- `tools/contracts/model.py`: pydantic `Contract`, `Column`, `QualityRule`, `Sla`; `load(path: Path) -> Contract`.
- `lint.py`: `lint(paths: list[Path]) -> list[str]` (errors: invalid schema, duplicate column, `domain` ≠ parent folder name, `object` not under `<domain>_DB.PRODUCT`, quality rule referencing unknown column).
- `validate.py`: `diff_schema(contract: Contract, actual: list[tuple[str, str, bool]]) -> list[str]` (pure: compares name, base type family — e.g. `NUMBER(18,2)` vs `NUMBER` matches on family `NUMBER` — and nullability; reports missing, extra, mismatched); `fetch_columns(conn, fqn: str) -> list[tuple[str,str,bool]]` from `<DB>.INFORMATION_SCHEMA.COLUMNS`.
- CLI: `python -m tools.contracts lint contracts/` and `python -m tools.contracts validate contracts/`; exit code 1 on any error.

- [ ] **Step 1: Failing unit tests** `tests/unit/test_contracts.py`:
  - `test_valid_contract_lints_clean` → `lint([sales path]) == []`.
  - `test_domain_folder_mismatch` → error mentioning `domain`.
  - `test_quality_rule_unknown_column` → error mentioning the column.
  - `test_diff_schema_detects_missing_column`, `..._extra_column`, `..._type_family_mismatch` (`DATE` vs `TEXT`), `..._nullability_mismatch`.
  - `test_diff_schema_number_precision_ok` (`NUMBER(18,2)` vs `NUMBER(38,0)` → no error; family match is intentional).
- [ ] **Step 2: Run** `pytest tests/unit -v` → FAIL (module not found).
- [ ] **Step 3: Implement** model, lint, validate, CLI; write both contracts matching Tasks 6/7 views.
- [ ] **Step 4: Run** unit tests → PASS; `python -m tools.contracts validate contracts/` against live account → exit 0. Then rename a column in the contract locally → exit 1 (drift detection), revert.
- [ ] **Step 5: PR (CI python job green) → merge → commit.**

---

### Task 10: DMFs, quality monitoring view, contract registry (Sales product)

> **SUPERSEDED (Standard edition):** DMFs are unavailable. Implemented as `2026-11-29-task10-quality-standard.md` (complete).

**Files:**
- Create: `migrations/sales/V1.2.0__dmf.sql`, `migrations/platform/V1.0.0__monitoring.sql`, `migrations/platform/R__contract_registry.sql`, `tests/smoke/test_10_quality.py`
- Optional stretch: `tools/contracts/generate.py` + test, emitting `migrations/<domain>/R__contract_<name>.sql` (tags + DMF statements) and a CI check that regenerated output == committed.

**Interfaces:**
- Custom DMF `SALES_DB.CURATED.DMF_NEGATIVE_REVENUE_COUNT(ARG_T TABLE(ARG_C NUMBER)) RETURNS NUMBER`.
- On `SALES_DB.CURATED.MART_DAILY_REVENUE`: `DATA_METRIC_SCHEDULE = 'TRIGGER_ON_CHANGES'`; attach `SNOWFLAKE.CORE.NULL_COUNT(ORDER_DATE)`, `SNOWFLAKE.CORE.DUPLICATE_COUNT` per contract (if multi-column dup is unsupported, use a custom DMF over a concatenated key), `SNOWFLAKE.CORE.FRESHNESS(_BUILT_AT)`, `SNOWFLAKE.CORE.ROW_COUNT`, custom DMF on `NET_REVENUE`. Tags on mart: `DOMAIN='SALES'`, `PRODUCT_TIER='GOLD'`, `DATA_OWNER='sales-team'`.
- `PLATFORM_DB.MONITORING.DATA_QUALITY` view: latest value per (table, metric, column) from `SNOWFLAKE.LOCAL.DATA_QUALITY_MONITORING_RESULTS` with `IS_BREACH` computed against `PLATFORM_DB.CONTRACTS.CONTRACT_RULES`.
- `PLATFORM_DB.CONTRACTS.PRODUCTS(NAME, DOMAIN, OWNER, VERSION, OBJECT, TIER, SLA_FRESHNESS_HOURS, CONTRACT_PATH)` and `CONTRACT_RULES(PRODUCT, METRIC, COLUMN_NAME, MAX_VALUE, MIN_VALUE)`; `R__contract_registry.sql` repopulates both (hand-written from YAML for now; generated if stretch done).

- [ ] **Step 1: Failing smoke test**: `SELECT * FROM TABLE(SALES_DB.INFORMATION_SCHEMA.DATA_METRIC_FUNCTION_REFERENCES(REF_ENTITY_NAME => 'SALES_DB.CURATED.MART_DAILY_REVENUE', REF_ENTITY_DOMAIN => 'TABLE'))` returns ≥ 5 rows incl. `DMF_NEGATIVE_REVENUE_COUNT`; `PLATFORM_DB.CONTRACTS.PRODUCTS` contains `sales_daily_revenue`; `SELECT * FROM PLATFORM_DB.MONITORING.DATA_QUALITY` executes (rows may be empty until first trigger).
- [ ] **Step 2: Run** → FAIL. **Step 3: Implement. Step 4: PR → merge → deploy → PASS.**
- [ ] **Step 5: Human**: call `SP_BUILD_MART()` once, wait ~5 min, confirm rows in `DATA_QUALITY`; Snowsight → table → Data Quality tab.
- [ ] **Step 6: Commit** (ADR `0005-data-contracts.md`).

---

### Task 11 (nice-to-have): Publish — share + organization listing

**Files:**
- Create: `migrations/sales/V1.3.0__share.sql` (or `bootstrap/02_listing.sql` if it needs ORGADMIN/ACCOUNTADMIN), `listings/sales_daily_revenue.yaml` (listing manifest: title, description, contract link, sample queries, approval flow)

- [ ] **Step 1 (human)**: check org capabilities: `SHOW ORGANIZATION ACCOUNTS;` as ORGADMIN; try granting `CREATE ORGANIZATION LISTING`.
- [ ] **Step 2**: create share `SALES_DAILY_REVENUE_SHARE` with `SALES_DB.PRODUCT.SALES_DAILY_REVENUE` (secure view — required for shares).
- [ ] **Step 3**: if allowed, `CREATE ORGANIZATION LISTING ... SHARE SALES_DAILY_REVENUE_SHARE AS '<manifest>'` targeting the org; otherwise record the blocker in `docs/adr/0006-sharing.md` with the in-account path as the working equivalent and the manifest as "ready to publish".
- [ ] **Step 4: Verify**: `SHOW SHARES` lists the share with the view; listing visible under Data Sharing → Internal Marketplace (if created). **Commit.**

---

### Task 12 (nice-to-have): Observability queries, roadmap, interview map

**Files:**
- Create: `docs/queries/observability.sql` (ACCESS_HISTORY: who read which product; OBJECT_DEPENDENCIES/lineage; TASK_HISTORY; WAREHOUSE_METERING_HISTORY per domain), `docs/roadmap.md`, `docs/interview-map.md`, `README.md`, `docs/adr/0001-iac-split.md`

- [ ] **Step 1**: write queries; run each in Snowsight (ACCOUNT_USAGE latency up to ~3h — note it).
- [ ] **Step 2**: `docs/roadmap.md`: phases — foundation/platform team → 1–2 lighthouse domains → self-serve templates (domain module) → federated governance → marketplace/discovery → cost chargeback → AI enablement; risks and success metrics.
- [ ] **Step 3**: `docs/interview-map.md`: each interview question Q1–Q7 → the files/objects/demos in this repo that back the answer, plus the deferred items (S3, Cortex) with a one-paragraph "how I'd do it".
- [ ] **Step 4: Commit.**
