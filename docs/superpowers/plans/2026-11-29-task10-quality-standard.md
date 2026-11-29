# Task 10 (Standard edition): Contract-driven quality checks, monitoring view, contract registry

**Status: COMPLETE (2026-11-29)** — see `CLAUDE.md` status block and the ADR.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (native, per `CLAUDE.md`) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the unavailable Data Metric Functions with checks generated from the YAML contracts: each producer gets `SP_RUN_QUALITY_CHECKS()` that evaluates its contract's `quality` rules against its PRODUCT view and appends to a central results table; the platform owns a contract registry and a `DATA_QUALITY` view that flags breaches.

**Architecture:** Replaces Task 10 of `2026-11-28-snowflake-data-mesh.md` (`CREATE DATA METRIC FUNCTION` → "Unsupported feature" on Standard; no `SNOWFLAKE.LOCAL.DATA_QUALITY_MONITORING_RESULTS`). `tools/contracts/generate.py` turns each contract into (a) `migrations/<domain>/R__quality_checks.sql` (a procedure, EXECUTE AS OWNER, owned by `<D>_ENGINEER`) and (b) one shared `migrations/platform/R__contract_registry.sql`. Generated files are committed; CI fails if regeneration differs. Results land in `PLATFORM_DB.MONITORING.QUALITY_RESULTS` (domain engineers get INSERT only, granted in the platform migration by the table owner). Sales runs the procedure as a task after the mart build; Customer is run manually (Sales is the must-have).

**Tech Stack:** Python 3.11 (pydantic model already in `tools/contracts`), schemachange R/V scripts, Snowflake SQL (`QUALIFY`, EXECUTE AS OWNER procedures), pytest (unit + smoke).

**Spec:** `docs/superpowers/specs/2026-11-28-snowflake-data-mesh-design.md` (quality/contract section), with the Standard substitutions above; ADR 0005 records the deviation.

## Findings from the Task 10 review (why the plan changed)

1. **DMFs and `TRIGGER_ON_CHANGES` are unavailable** → generated SQL checks + results table (this plan).
2. **Contract columns ≠ mart columns.** Rules reference `LAST_REFRESHED_AT` (the view name); the mart column is `_BUILT_AT`. Checks therefore run against the contract's `object` (the PRODUCT view, i.e. what consumers see), not `backing_table`.
3. **`migrations/platform/` does not exist yet**, though `PLATFORM_ADMIN` is already wired into `deploy_migrations.sh` (change table `PLATFORM_DB.SCHEMACHANGE.CHANGE_HISTORY_PLATFORM`; `PLATFORM_ADMIN` owns `PLATFORM_DB`).
4. **Terraform runs before migrations**, so INSERT on a table that a migration creates cannot be a Terraform grant. Grants go in the platform migration (table owner grants), same precedent as `migrations/governance/R__grants.sql`.
5. **Sales mart has no tags** (the original Task 10 intended `DOMAIN/PRODUCT_TIER/DATA_OWNER`); Customer's mart was tagged `PRODUCT_TIER = 'GOLD'` in V1.0.3 but its contract says `SILVER`. Ruling: **the contract is the source of truth**; a smoke test compares tag to registry and a Customer migration re-tags to SILVER.
6. **Contract `name` is an unconstrained string** that the generator would embed in SQL literals → constrain with a pattern.
7. **Adding a task to the Sales graph** touches `scripts/demo_tasks.sh` and the "all tasks suspended" assertion in `tests/smoke/test_06_sales_transform.py` (currently 5 tasks).

## Global Constraints

(from the main plan; all still apply)
- Repo is PUBLIC: no keys or account identifiers in committed files.
- Terraform before migrations; migration order `governance, platform, sales, customer, marketing`. Run: `source ~/.snowflake/sf-data-mesh.env; scripts/deploy_migrations.sh`. Commits straight to `main`.
- All tasks created **suspended**; resume only via `scripts/demo_tasks.sh`.
- Consumers get no access outside PRODUCT; they must get "insufficient privileges" on anything in `PLATFORM_DB.MONITORING`.
- Smoke fixture: `sf(sql, role=...)` with `USE SECONDARY ROLES NONE`.

## Review Focus

1. **A consumer or foreign engineer forging results** — `MARKETING_CONSUMER` (and `SALES_ENGINEER` on a Customer product row is accepted by design: INSERT is table-wide) must at least not be able to INSERT/UPDATE/DELETE; test the consumer. (Task 10.2)
2. **No data yet / mart empty** — a rule with no result row must show `IS_BREACH IS NULL`, not false. (10.2)
3. **Repeated runs** — results append; the view must still return exactly one row per (product, metric, column). (10.2)
4. **Multi-column duplicate and zero-row table** — `DUPLICATE_COUNT` over `[ORDER_DATE, NATION_KEY, ORDER_PRIORITY]` and `FRESHNESS` on an empty table (`MAX` is NULL → value NULL, which counts as breach for a max rule). (10.1 unit; 10.3 smoke)
5. **Generated files drift from contracts** — editing a YAML without regenerating must fail CI. (10.1)

## File Structure

```
tools/contracts/generate.py                       render_checks_sql, render_registry_sql, write_all (pure, no Snowflake)
tools/contracts/__main__.py                       + `generate <dir> [--check]`
tests/unit/test_generate.py                       unit tests
migrations/platform/V1.0.0__monitoring.sql        registry tables, QUALITY_RESULTS, DATA_QUALITY view, grants
migrations/platform/R__contract_registry.sql      GENERATED
migrations/sales/R__quality_checks.sql            GENERATED
migrations/customer/R__quality_checks.sql         GENERATED
migrations/sales/V1.2.0__governance_apply.sql     tags on MART_DAILY_REVENUE
migrations/sales/V1.2.1__quality_task.sql         T_QUALITY_CHECK after T_BUILD_MART
migrations/customer/V1.0.5__retag_tier.sql        PRODUCT_TIER = 'SILVER'
tests/smoke/test_10_quality.py
docs/adr/0005-data-contracts.md
```

---

### Task 10.1: Generator + CI drift check

**Files:**
- Create: `tools/contracts/generate.py`, `tests/unit/test_generate.py`
- Modify: `tools/contracts/model.py` (`name` pattern `^[a-z][a-z0-9_]*$`), `tools/contracts/__main__.py`, `contracts/schema.json` (regenerate via `python -m tools.contracts schema > contracts/schema.json`), `.github/workflows/ci.yml` (python job)

**Interfaces:**
- Produces:
  - `render_checks_sql(c: Contract) -> str` — one file: `CREATE OR REPLACE PROCEDURE <DOMAIN>_DB.CURATED.SP_RUN_QUALITY_CHECKS() RETURNS VARCHAR LANGUAGE SQL EXECUTE AS OWNER`; body is one `INSERT INTO PLATFORM_DB.MONITORING.QUALITY_RESULTS (PRODUCT, METRIC, COLUMN_NAME, VALUE, CHECKED_AT) SELECT …` per rule (`CHECKED_AT = CURRENT_TIMESTAMP()`), returning `'<n> checks'`. Rules are evaluated against `c.object`.
  - `render_registry_sql(contracts: list[Contract]) -> str` — `TRUNCATE TABLE` + `INSERT` into `PLATFORM_DB.CONTRACTS.PRODUCTS(NAME, DOMAIN, OWNER, VERSION, OBJECT, TIER, SLA_FRESHNESS_HOURS, CONTRACT_PATH)` and `CONTRACT_RULES(PRODUCT, METRIC, COLUMN_NAME, MIN_VALUE, MAX_VALUE)`. Contracts sorted by name, rules in contract order → deterministic.
  - `generate(contracts_dir: Path, repo_root: Path, check: bool) -> list[str]` — returns paths that differ (check) or were rewritten.
- Metric SQL (value column is always a single NUMBER; `COLUMN_NAME` is the rule's column, columns joined with `,` for multi, `'*'` for none):
  - `NULL_COUNT` → `COUNT_IF(<col> IS NULL)`
  - `DUPLICATE_COUNT` → `COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT <cols> FROM <object>))`
  - `FRESHNESS` → `DATEDIFF('second', MAX(<col>), CURRENT_TIMESTAMP())`
  - `ROW_COUNT` → `COUNT(*)`
  - `NEGATIVE_REVENUE_COUNT` → `COUNT_IF(<col> < 0)`
- Registry bounds: `MAX_VALUE = max` or `max_seconds`; `MIN_VALUE = min`; absent → `NULL`.

- [ ] **Step 1: Write failing unit tests** in `tests/unit/test_generate.py`, loading the real `contracts/sales/sales_daily_revenue.yaml`:
  - `test_checks_sql_has_one_insert_per_rule` (5 `INSERT INTO PLATFORM_DB.MONITORING.QUALITY_RESULTS` for Sales, 3 for Customer).
  - `test_duplicate_multicolumn` asserts the SQL contains `SELECT DISTINCT ORDER_DATE, NATION_KEY, ORDER_PRIORITY FROM SALES_DB.PRODUCT.SALES_DAILY_REVENUE` and `'ORDER_DATE,NATION_KEY,ORDER_PRIORITY'` as the column label.
  - `test_freshness_and_rowcount_bounds` asserts the registry has `('sales_daily_revenue','FRESHNESS','LAST_REFRESHED_AT',NULL,86400)` and `('sales_daily_revenue','ROW_COUNT','*',1,NULL)` rows (match on the rendered tuple text).
  - `test_output_is_deterministic` (render twice, equal; contracts passed in reverse order give the same registry).
  - `test_check_mode_detects_drift` (tmp_path repo: generate, then append a line to a generated file → `generate(..., check=True)` returns that path; untouched → `[]`).
  - `test_name_pattern_rejects_quote` (`name: "a'b"` fails model validation).
- [ ] **Step 2: Run** `.venv/bin/pytest tests/unit -q` → FAIL (module missing).
- [ ] **Step 3: Implement** `generate.py` and the model pattern; add `generate` subcommand to `__main__.py` (`--check` exits 1 and prints `DRIFT <path>` per differing file). Output paths: `migrations/<domain lowercase>/R__quality_checks.sql`, `migrations/platform/R__contract_registry.sql`. Header comment in each: `-- GENERATED by tools/contracts generate; do not edit`.
- [ ] **Step 4: Run** unit tests → PASS. Then `.venv/bin/python -m tools.contracts generate contracts/` and `generate contracts/ --check` → exit 0. Regenerate `contracts/schema.json`.
- [ ] **Step 5: CI**: in `ci.yml` python job add `python -m tools.contracts generate contracts/ --check` after lint.
- [ ] **Step 6: Commit** `feat(contracts): generate quality-check procs and registry from contracts (Task 10.1)`.

---

### Task 10.2: Platform monitoring objects (migration, grants, view)

**Files:**
- Create: `migrations/platform/V1.0.0__monitoring.sql`, `tests/smoke/test_10_quality.py` (first tests)
- Committed from 10.1: `migrations/platform/R__contract_registry.sql`

**Interfaces:**
- Produces (all owned by `PLATFORM_ADMIN`):
  - `PLATFORM_DB.CONTRACTS.PRODUCTS`, `PLATFORM_DB.CONTRACTS.CONTRACT_RULES` (columns as in 10.1; `MIN_VALUE`, `MAX_VALUE` NUMBER nullable).
  - `PLATFORM_DB.MONITORING.QUALITY_RESULTS(PRODUCT VARCHAR, METRIC VARCHAR, COLUMN_NAME VARCHAR, VALUE NUMBER, CHECKED_AT TIMESTAMP_LTZ)`.
  - View `PLATFORM_DB.MONITORING.DATA_QUALITY(PRODUCT, METRIC, COLUMN_NAME, VALUE, CHECKED_AT, MIN_VALUE, MAX_VALUE, IS_BREACH)`: driven from `CONTRACT_RULES` LEFT JOIN the latest `QUALITY_RESULTS` row per (PRODUCT, METRIC, COLUMN_NAME) (`QUALIFY ROW_NUMBER() … ORDER BY CHECKED_AT DESC = 1`). `IS_BREACH` = NULL when no result; else `VALUE IS NULL OR (MAX_VALUE IS NOT NULL AND VALUE > MAX_VALUE) OR (MIN_VALUE IS NOT NULL AND VALUE < MIN_VALUE)`.
  - Grants (by `PLATFORM_ADMIN` as owner): `USAGE` on schema `MONITORING` and `INSERT` on `QUALITY_RESULTS` to `SALES_ENGINEER`, `CUSTOMER_ENGINEER` (Marketing has no product, so none); `SELECT` on `DATA_QUALITY` to the same two engineers (they see the whole view; acceptable, note in ADR).

- [ ] **Step 1: Failing smoke tests** (`test_10_quality.py`, helpers copied from test_06):
  - `test_registry_matches_contracts`: as `PLATFORM_ADMIN`, `PRODUCTS` has `sales_daily_revenue` (tier GOLD, domain SALES) and `customer_profile` (tier SILVER); `CONTRACT_RULES` count per product equals the number of `quality` entries in the YAML (load YAML in the test).
  - `test_consumer_cannot_write_results`: `MARKETING_CONSUMER` running `INSERT INTO PLATFORM_DB.MONITORING.QUALITY_RESULTS …` and `SELECT` on `DATA_QUALITY` both raise a privileges error (`pytest.raises(Exception, match="(?i)insufficient|does not exist or not authorized")`).
  - `test_view_breach_logic`: as `PLATFORM_ADMIN` insert a synthetic row (`'sales_daily_revenue','NEGATIVE_REVENUE_COUNT','NET_REVENUE', 3, DATEADD('minute', 5, CURRENT_TIMESTAMP())`); assert the view row has `IS_BREACH` true; in `finally` delete that synthetic row. Also assert a rule with no result row (use `customer_profile` `NULL_COUNT` before any customer run only if the table has none for it; otherwise skip that assert — do not delete real data).
- [ ] **Step 2: Run** `pytest -m smoke tests/smoke/test_10_quality.py -q` → FAIL.
- [ ] **Step 3: Implement** `V1.0.0__monitoring.sql` (`CREATE TABLE IF NOT EXISTS`, `CREATE OR REPLACE VIEW`, grants). Run `scripts/deploy_migrations.sh`; platform applies V1.0.0 + R registry.
- [ ] **Step 4: Run** the tests → PASS. Re-run deploy: platform `0 applied` (R script unchanged).
- [ ] **Step 5: Commit** `feat(platform): contract registry, quality results and DATA_QUALITY view (Task 10.2)`.

---

### Task 10.3: Domain procedures, tags, task, end-to-end

**Files:**
- Create: `migrations/sales/V1.2.0__governance_apply.sql`, `migrations/sales/V1.2.1__quality_task.sql`, `migrations/customer/V1.0.5__retag_tier.sql`
- Committed from 10.1: `migrations/{sales,customer}/R__quality_checks.sql`
- Modify: `scripts/demo_tasks.sh` (include `T_QUALITY_CHECK` — read the script first), `tests/smoke/test_06_sales_transform.py` (suspended-task assertion now expects 6 tasks), `tests/smoke/test_10_quality.py`

**Interfaces:**
- Consumes: Task 10.2 objects; existing `SALES_DB.CURATED.SP_BUILD_MART()`, `T_BUILD_MART`, `T_ROOT`; Governance tags `PLATFORM_DB.GOVERNANCE.{DOMAIN,DATA_OWNER,PRODUCT_TIER}` (pattern: `migrations/customer/V1.0.3__governance_apply.sql`).
- Produces: `SALES_DB.CURATED.SP_RUN_QUALITY_CHECKS()`, `CUSTOMER_DB.CURATED.SP_RUN_QUALITY_CHECKS()`; task `SALES_DB.CURATED.T_QUALITY_CHECK` (`WAREHOUSE = WH_SALES`, `AFTER SALES_DB.CURATED.T_BUILD_MART`, created suspended; the root is suspended so no `ALTER` needed).

- [ ] **Step 1: Failing smoke tests** in `test_10_quality.py`:
  - `test_sales_checks_end_to_end`: as `SALES_ENGINEER` call `SP_BUILD_MART()`, then `SP_RUN_QUALITY_CHECKS()` → returns `'5 checks'`; as `PLATFORM_ADMIN` the view has 5 Sales rows, all with `IS_BREACH` false (mart freshly built so FRESHNESS holds).
  - `test_repeated_run_keeps_one_row_per_rule`: run the procedure again; view still has 5 Sales rows.
  - `test_customer_checks_run`: as `CUSTOMER_ENGINEER` call `CUSTOMER_DB.CURATED.SP_RUN_QUALITY_CHECKS()` → `'3 checks'`, view has 3 Customer rows, none breached (if `MART_CUSTOMER_PROFILE` is empty, call `SP_MERGE_CUSTOMER()` first — check how test_07 populates it).
  - `test_product_tags_match_registry`: for each of the two marts, `INFORMATION_SCHEMA.TAG_REFERENCES` (or `SNOWFLAKE.INFORMATION_SCHEMA.TAG_REFERENCES(<fqn>,'TABLE')`) shows `DOMAIN`, `DATA_OWNER`, `PRODUCT_TIER` equal to the contract's domain/owner/tier.
  - `test_quality_task_suspended`: `SHOW TASKS IN SCHEMA SALES_DB.CURATED` includes `T_QUALITY_CHECK` with state `suspended`.
- [ ] **Step 2: Run** → FAIL.
- [ ] **Step 3: Implement** the three migrations (tags `DOMAIN='SALES'`, `DATA_OWNER='sales-team'`, `PRODUCT_TIER='GOLD'` for the Sales mart; Customer re-tag to `'SILVER'`); update `demo_tasks.sh` and test_06. Deploy with `scripts/deploy_migrations.sh`.
- [ ] **Step 4: Run** `pytest -m smoke tests/smoke -q` → all pass (previous 71 + new). Redeploy → `0 applied` everywhere. `generate contracts/ --check` still clean.
- [ ] **Step 5: Demo check (human-visible, costs credits)**: `scripts/demo_tasks.sh resume`, execute the Sales graph, confirm `T_QUALITY_CHECK` SUCCEEDED in Task History and `SELECT * FROM PLATFORM_DB.MONITORING.DATA_QUALITY`, then `scripts/demo_tasks.sh suspend` and verify all 6 tasks suspended.
- [ ] **Step 6: ADR `docs/adr/0005-data-contracts.md`** (use the `write-adr` skill): contract → generated checks instead of DMFs; why checks target the PRODUCT view; central results table with INSERT-only domain grants and the accepted weakness (table-wide INSERT, a domain could write another's rows; an Enterprise version would use DMFs whose results Snowflake writes itself); what Enterprise adds (`TRIGGER_ON_CHANGES`, Snowsight Data Quality tab, expectations); contract-wins ruling on tier. Update `CLAUDE.md` status (Task 10 complete, point to this plan) and the main plan's Task 10 block ("superseded by `2026-11-29-task10-quality-standard.md`").
- [ ] **Step 7: Commit** `feat(quality): domain check procs, tags, quality task, ADR 0005 (Task 10.3)`.

---

## Self-review

- **Spec coverage:** DMF intent (null/dup/freshness/row-count/custom negative revenue) → 5 metrics; `DATA_QUALITY` view with `IS_BREACH`; registry (`PRODUCTS`, `CONTRACT_RULES`); tags on mart; ADR 0005; stretch generator promoted to core because "contract-driven" is the substitute. Snowsight Data Quality tab is intentionally dropped (Enterprise).
- **Type consistency:** `render_checks_sql`/`render_registry_sql`/`generate` named identically in 10.1 tests and CLI; table/column names identical in 10.1 SQL, 10.2 DDL and 10.3 tests; registry label `'*'` for no-column rules is the same in generator and tests.
- **Decision for you:** Customer tier — plan follows the contract (SILVER) and re-tags; say so if you prefer GOLD and I'll flip the contract instead.
