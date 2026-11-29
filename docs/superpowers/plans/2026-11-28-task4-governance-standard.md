# Task 4 (Standard edition): Governance — tags, masking/row-filter functions, migrations runner

**Status: COMPLETE (2026-11-29)** — see `CLAUDE.md` status block and the ADR.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (native, per `CLAUDE.md`) to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Central governance on a **Standard** account: five tags with allowed values, tag-apply rights for domain engineers, and secure SQL functions + a mapping table that domains use inside their PRODUCT secure views for PII masking and region row filtering. Also delivers the schemachange runner.

**Architecture:** Replaces Task 4 of `2026-11-28-snowflake-data-mesh.md` (decision 2026-11-28: stay on Standard; `CREATE ROW ACCESS POLICY` / masking policies are unavailable). Tags are Terraform (`GOVERNANCE_ADMIN` provider alias). The mapping table and functions are schemachange migrations run as `GOVERNANCE_ADMIN`. Enforcement moves from *policy objects bound to columns* to a *convention*: PRODUCT secure views call `GOVERNANCE.MASK_PII_STRING(...)` and filter with `GOVERNANCE.REGION_ALLOWED(...)`. Because nothing forces a view author to do this, Task 7 adds a tag-coverage test as the compensating control.

**Tech Stack:** Terraform `snowflakedb/snowflake ~> 2.0`, schemachange 4.x, Snowflake SQL (secure SQL UDFs, `IS_ROLE_IN_SESSION`), pytest smoke tests (`tests/smoke/conftest.py` `sf(sql, role)` fixture).

**Spec:** `docs/superpowers/specs/2026-11-28-snowflake-data-mesh-design.md` §7.5 (Governance) — implemented with the Standard-edition substitutions listed above; ADR 0003 records the deviation.

## Global Constraints

(from the main plan; all still apply)
- Repo is PUBLIC: no keys or account identifiers in committed files.
- Naming: `PLATFORM_DB.GOVERNANCE`, roles `GOVERNANCE_ADMIN`, `<D>_OWNER|ENGINEER|CONSUMER` (D ∈ SALES, CUSTOMER, MARKETING). Hierarchy `PLATFORM_ADMIN > OWNER > ENGINEER > CONSUMER`, so `IS_ROLE_IN_SESSION('X_ENGINEER')` is also true for `X_OWNER`.
- Human admin user is lowercase `"tuzhanskyi"` (quote it) if it appears in any SQL/Terraform.
- Terraform applied **locally** (ADR 0001): `export SNOWFLAKE_PRIVATE_KEY="$(cat $SNOWFLAKE_PRIVATE_KEY_PATH)"; terraform -chdir=terraform apply`. Commits go straight to `main`.
- Migrations order: `governance, platform, sales, customer, marketing`; Terraform always before migrations.
- Region values are TPC-H uppercase: `AFRICA, AMERICA, ASIA, EUROPE, MIDDLE EAST`; matching is exact.

## Review Focus

1. **Secondary roles defeat `IS_ROLE_IN_SESSION` masking** — a session with `USE SECONDARY ROLES ALL` and several `*_ENGINEER` roles sees unmasked data. Expected: the `sf` fixture disables them; a characterization test documents the leak (Task 4.2).
2. **NULL inputs** — `MASK_PII_STRING(NULL, …)` returns NULL (not the mask string) for everyone; `REGION_ALLOWED(NULL)` is FALSE (fail closed) except for `CUSTOMER_ENGINEER`-and-above, who see everything (Task 4.2).
3. **Unmapped role = default deny** — `SALES_ENGINEER` has no `REGION_ACCESS` rows, so `REGION_ALLOWED('EUROPE')` is FALSE for it (Task 4.2).
4. **Consumers must not read or tamper with the mapping table** — `MARKETING_ENGINEER` cannot `SELECT` `REGION_ACCESS` directly; `CUSTOMER_ENGINEER` cannot `INSERT` into it (central-owned) (Task 4.2).
5. **Re-deploy is idempotent** — second `scripts/deploy_migrations.sh` run applies 0 scripts; second `terraform plan` = "No changes" (Task 4.3).

---

## File Structure

```
terraform/modules/governance/{main,variables,outputs}.tf   5 tags + APPLY grants + engineer USAGE on PLATFORM_DB.GOVERNANCE
terraform/governance.tf                                     module "governance" wiring
terraform/platform.tf                                       (modify) GOVERNANCE_ADMIN rights on PLATFORM_DB.SCHEMACHANGE
migrations/governance/V1.0.0__region_access.sql             REGION_ACCESS table
migrations/governance/R__functions.sql                      MASK_PII_STRING, REGION_ALLOWED (secure UDFs)
migrations/governance/R__grants.sql                         object grants on the table/functions
migrations/governance/R__region_access_seed.sql             declarative seed (INSERT OVERWRITE)
scripts/deploy_migrations.sh                                schemachange runner
tests/smoke/test_04_governance.py                           smoke tests (Tasks 4.1, 4.2, 4.3 add to it)
.github/workflows/deploy.yml                                (modify) run migrations before smoke
docs/adr/0003-federated-governance.md                       ADR
```

---

### Task 4.1: Tags and tag-apply access (Terraform)

**Files:**
- Create: `terraform/modules/governance/{main,variables,outputs}.tf`, `terraform/governance.tf`, `tests/smoke/test_04_governance.py`
- Modify: `terraform/platform.tf` (add grant, see below)

**Interfaces:**
- Produces tags in `PLATFORM_DB.GOVERNANCE`, owned by `GOVERNANCE_ADMIN` (provider alias `snowflake.governance`):

  | Tag | Allowed values |
  |---|---|
  | `DOMAIN` | `SALES, CUSTOMER, MARKETING` |
  | `DATA_OWNER` | (free text, no allowed values) |
  | `PII` | `NONE, CONTACT, IDENTIFIER` |
  | `SENSITIVITY` | `PUBLIC, INTERNAL, CONFIDENTIAL` |
  | `PRODUCT_TIER` | `GOLD, SILVER, BRONZE` |

- Module variables: `database` (string), `schema` (string), `engineer_roles` (list(string)); outputs: `tag_names` (map name → fully-qualified name).
- `governance.tf` passes `engineer_roles = [module.sales.engineer_role, module.customer.engineer_role, module.marketing.engineer_role]` (outputs exist in `modules/domain/outputs.tf`; confirm names there).
- Grants (provider `snowflake.security`, needs MANAGE GRANTS), to each engineer role: `USAGE` on database `PLATFORM_DB`, `USAGE` on schema `PLATFORM_DB.GOVERNANCE`, `APPLY` on each of the five tags. Resolves the deferred item "engineers need USAGE on PLATFORM_DB.GOVERNANCE for tag use".
- `terraform/platform.tf`: add `snowflake_grant_privileges_to_account_role` giving `GOVERNANCE_ADMIN` `all_privileges` on schema `PLATFORM_DB.SCHEMACHANGE` (its change-history table lives there; currently it only has rights on `GOVERNANCE`). Also needs `USAGE` on that schema's database, already granted by `gov_db`.

- [ ] **Step 1: Write failing smoke tests** in `tests/smoke/test_04_governance.py` (mark with `pytestmark = pytest.mark.smoke`):
  - `test_five_tags_exist`: `SELECT TAG_NAME FROM PLATFORM_DB.INFORMATION_SCHEMA.TAGS WHERE TAG_SCHEMA='GOVERNANCE'` (role `GOVERNANCE_ADMIN`) as a set == `{DOMAIN, DATA_OWNER, PII, SENSITIVITY, PRODUCT_TIER}`.
  - `test_tag_allowed_values`: `SELECT SYSTEM$GET_TAG_ALLOWED_VALUES('PLATFORM_DB.GOVERNANCE.<T>')` → `json.loads` set equals the table above for `DOMAIN`, `PII`, `SENSITIVITY`, `PRODUCT_TIER`.
  - `test_engineers_can_apply_tags` parametrized over `(SALES, CURATED)`, `(CUSTOMER, CURATED)`, `(MARKETING, WORK)`: as `<D>_ENGINEER` create table `<D>_DB.<schema>.GOV_PROBE(C INT)`, `ALTER TABLE … SET TAG PLATFORM_DB.GOVERNANCE.DOMAIN = '<D>'`, assert `SELECT SYSTEM$GET_TAG('PLATFORM_DB.GOVERNANCE.DOMAIN','<D>_DB.<schema>.GOV_PROBE','TABLE')` == `'<D>'`; drop table in `finally`.
  - `test_invalid_tag_value_rejected`: setting `DOMAIN = 'FINANCE'` raises `snowflake.connector.errors.ProgrammingError`.
- [ ] **Step 2: Run** `.venv/bin/pytest -m smoke tests/smoke/test_04_governance.py -q` → FAIL (tags missing).
- [ ] **Step 3: Implement** module + `governance.tf` + the `platform.tf` grant. Use `snowflake_tag` (with `allowed_values`) for the tags and `snowflake_grant_privileges_to_account_role` (`on_schema_object { object_type = "TAG" … }` with `privileges = ["APPLY"]`) for apply rights; `for_each` over `engineer_roles × tag names`. Run `terraform -chdir=terraform fmt && validate && plan`; the plan must show only additions.
- [ ] **Step 4: Apply locally** (`terraform -chdir=terraform apply`), re-run the tests → PASS; run `plan` again → "No changes".
- [ ] **Step 5: Commit** `feat(terraform): governance tags and tag-apply grants` (straight to `main`).

---

### Task 4.2: Mapping table, mask/filter functions, migration runner

**Files:**
- Create: `migrations/governance/V1.0.0__region_access.sql`, `R__functions.sql`, `R__grants.sql`, `R__region_access_seed.sql`, `scripts/deploy_migrations.sh`
- Modify: `tests/smoke/test_04_governance.py`

**Interfaces:**
- Table `PLATFORM_DB.GOVERNANCE.REGION_ACCESS(ROLE_NAME STRING NOT NULL, REGION_NAME STRING NOT NULL)`, owned by `GOVERNANCE_ADMIN`. Seed (declarative `INSERT OVERWRITE INTO … VALUES`): `('MARKETING_ENGINEER','EUROPE')`, `('MARKETING_ENGINEER','AMERICA')`, `('CUSTOMER_CONSUMER','EUROPE')`.
- `PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(VAL STRING, OWNER_DOMAIN STRING) RETURNS STRING` — `SECURE` SQL UDF. NULL → NULL; `IS_ROLE_IN_SESSION(OWNER_DOMAIN || '_ENGINEER')` → `VAL`; else `'***MASKED***'`.
- `PLATFORM_DB.GOVERNANCE.REGION_ALLOWED(REGION STRING) RETURNS BOOLEAN` — `SECURE` SQL UDF. TRUE if `IS_ROLE_IN_SESSION('CUSTOMER_ENGINEER')`; else TRUE iff `REGION` is not NULL and a `REGION_ACCESS` row exists with `IS_ROLE_IN_SESSION(ROLE_NAME) AND REGION_NAME = REGION`; else FALSE (fail closed). Written with `COALESCE(…, FALSE)` so it never returns NULL.
- `R__grants.sql` (run as `GOVERNANCE_ADMIN`): `USAGE` on both functions to each of the three `<D>_ENGINEER` roles; `SELECT` on `REGION_ACCESS` to `CUSTOMER_ENGINEER` only (the Customer views are owned by it, so view-owner rights cover other roles).
- `scripts/deploy_migrations.sh`: bash, `set -euo pipefail`. Targets `governance:GOVERNANCE_ADMIN:PLATFORM_DB platform:PLATFORM_ADMIN:PLATFORM_DB sales:SALES_ENGINEER:SALES_DB customer:CUSTOMER_ENGINEER:CUSTOMER_DB marketing:MARKETING_ENGINEER:MARKETING_DB`; skips targets whose `migrations/<t>` dir is missing. For each runs `schemachange deploy` with root folder `migrations/<t>`, role, warehouse (`WH_PLATFORM` for governance/platform, else `WH_<D>`), change history table `<DB>.SCHEMACHANGE.CHANGE_HISTORY_<T>` and create-change-history-table. Account is `${SNOWFLAKE_ORGANIZATION_NAME}-${SNOWFLAKE_ACCOUNT_NAME}`, user `${SNOWFLAKE_USER:-SVC_DEPLOYER}`, key from `SNOWFLAKE_PRIVATE_KEY_PATH`. **Confirm exact flag/env names with `schemachange deploy --help` for the pinned 4.x version** (connection args changed in 4.x).

- [ ] **Step 1: Write failing smoke tests** (add to `test_04_governance.py`; `sf(sql, role)`; helper `masked = '***MASKED***'`):
  - `test_region_access_seed`: as `GOVERNANCE_ADMIN`, `SELECT ROLE_NAME, REGION_NAME FROM PLATFORM_DB.GOVERNANCE.REGION_ACCESS` as a set equals the three seed rows.
  - `test_mask_pii_string_per_role`: `SELECT PLATFORM_DB.GOVERNANCE.MASK_PII_STRING('555-0100','CUSTOMER')` → `'555-0100'` as `CUSTOMER_ENGINEER` and `CUSTOMER_OWNER`; `masked` as `MARKETING_ENGINEER` and `SALES_ENGINEER`.
  - `test_mask_null_stays_null`: `MASK_PII_STRING(NULL,'CUSTOMER')` is `NULL` as `MARKETING_ENGINEER` (Review Focus 2).
  - `test_region_allowed_matrix`: parametrized `(role, region, expected)`: `(MARKETING_ENGINEER, EUROPE, True)`, `(MARKETING_ENGINEER, AMERICA, True)`, `(MARKETING_ENGINEER, ASIA, False)`, `(CUSTOMER_ENGINEER, ASIA, True)`, `(CUSTOMER_CONSUMER, EUROPE, True)`, `(CUSTOMER_CONSUMER, AMERICA, False)`, `(SALES_ENGINEER, EUROPE, False)` (Review Focus 3), `(MARKETING_ENGINEER, NULL, False)`, `(CUSTOMER_ENGINEER, NULL, True)`.
  - `test_mapping_table_is_central_owned` (Review Focus 4): `MARKETING_ENGINEER` `SELECT` on `REGION_ACCESS` raises `ProgrammingError`; `CUSTOMER_ENGINEER` `INSERT` raises `ProgrammingError`.
  - `test_end_to_end_secure_view_probe`: as `CUSTOMER_ENGINEER` create `SECURE VIEW CUSTOMER_DB.PRODUCT.GOV_PROBE` over `VALUES ('EUROPE','555'),('ASIA','666') AS T(REGION,PHONE)` selecting `REGION, PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(PHONE,'CUSTOMER') AS PHONE` with `WHERE PLATFORM_DB.GOVERNANCE.REGION_ALLOWED(REGION)`; `CUSTOMER_ENGINEER` sees both rows unmasked; `MARKETING_ENGINEER` (which holds `CUSTOMER_DB` `PRODUCT_R`) sees exactly `[('EUROPE','***MASKED***')]`; drop the view in `finally`. This proves the UDF + view-owner-rights chain end to end.
  - `test_secondary_roles_all_defeats_masking` (characterization, Review Focus 1): use the raw `_conn` fixture; `USE ROLE MARKETING_ENGINEER; USE SECONDARY ROLES ALL;` (the deployer holds all engineer roles) → `MASK_PII_STRING('555','CUSTOMER')` returns `'555'`; finally `USE SECONDARY ROLES NONE`. Docstring: documents why the fixture and `DEFAULT_SECONDARY_ROLES=()` exist.
- [ ] **Step 2: Run** → FAIL (objects missing).
- [ ] **Step 3: Implement** the four migration files and `deploy_migrations.sh` (`chmod +x`). Schemachange applies `V` first, then `R` alphabetically (`R__functions` → `R__grants` → `R__region_access_seed`), which satisfies the dependencies. Fallbacks, only if a test proves the need:
  - If `REGION_ALLOWED` fails for `MARKETING_ENGINEER` with insufficient privileges on `REGION_ACCESS` (UDF runs with caller rights on the table), also `GRANT SELECT ON REGION_ACCESS` and `USAGE` on both functions to all three engineer roles (the mapping is not sensitive); update the "central-owned" test to still forbid INSERT but allow SELECT, and record this in the ADR.
  - If a SQL UDF subquery is rejected, inline `EXISTS (SELECT 1 FROM PLATFORM_DB.GOVERNANCE.REGION_ACCESS …)` in a secure view `REGION_ALLOWED_V` and adapt the interface; record in the ADR.
- [ ] **Step 4: Run** `source ~/.snowflake/sf-data-mesh.env && scripts/deploy_migrations.sh` then `.venv/bin/pytest -m smoke tests/smoke/test_04_governance.py -q` → all PASS.
- [ ] **Step 5: Commit** `feat(governance): region mapping, secure mask/filter functions, migrations runner`.

---

### Task 4.3: CI deploy step, idempotency, ADR, docs

**Files:**
- Create: `docs/adr/0003-federated-governance.md`
- Modify: `.github/workflows/deploy.yml`, `CLAUDE.md`, `docs/superpowers/plans/2026-11-28-snowflake-data-mesh.md`

**Interfaces:**
- `deploy.yml`: replace the "Task 4 adds…" comment with a step `run: scripts/deploy_migrations.sh` immediately before `pytest -m smoke`. Add a comment that Terraform must have been applied locally before merging.
- ADR `0003-federated-governance.md` (use the `write-adr` skill; status accepted, 2026-11-28), bullets:
  1. Central policy ownership (`GOVERNANCE_ADMIN` owns tags, mapping table, functions) while domains apply tags and call functions in their own PRODUCT views — federated computational governance.
  2. Standard edition has no masking/row access policies (`CREATE ROW ACCESS POLICY` → "Unsupported feature"); masking/filtering is done by secure UDFs inside secure views; `PRODUCT` holds only views and consumers have only `PRODUCT_R`, so there is no bypass path.
  3. Trade-off: enforcement is by convention, not by the engine; compensating control = Task 7 tag-coverage test (every PII-tagged column must be wrapped in `MASK_PII_STRING` in the PRODUCT view DDL).
  4. Known limitation: secondary roles (Review Focus 1), mitigated by `DEFAULT_SECONDARY_ROLES=()` and the test fixture.
  5. What Enterprise adds: tag-based masking policies applied automatically by tag, row access policies bound to tables (no view convention), `ACCESS_HISTORY` lineage/audit, native DMFs.
  6. Any fallback taken in Task 4.2 (grants or inlined view).
- `CLAUDE.md`: mark Task 4 complete (date), point "Next" at Task 5, drop the "agree the cut list first" text, and note the new rulings (functions, convention, `R__` seed). Main plan: change the Task 4 heading to `✅ COMPLETE — superseded by 2026-11-28-task4-governance-standard.md`, update its Status block, and apply the amendments below to Tasks 7 and 10.

- [ ] **Step 1: Idempotency check (Review Focus 5):** run `scripts/deploy_migrations.sh` a second time → schemachange reports no scripts applied for `governance` (R scripts unchanged → skipped); `terraform -chdir=terraform plan` → "No changes". Paste both outputs into the commit message body or the ADR notes.
- [ ] **Step 2: Write** the ADR, edit `deploy.yml`, `CLAUDE.md` and the main plan.
- [ ] **Step 3: Run** the full suite `.venv/bin/pytest -m smoke tests/smoke -q` → all pass (Tasks 1–3 tests included; previously 18 + the new Task 4 tests).
- [ ] **Step 4: Commit** `docs: ADR 0003 governance on Standard; mark Task 4 complete` and push (the `deploy` workflow stays red until the GitHub secrets from Open decision 3 are set — report this, don't block on it).

---

## Amendments to later tasks (apply in Step 2 of Task 4.3)

- **Task 7 (Customer):** `V1.0.3__governance_apply.sql` applies **tags only** (`DOMAIN`, `DATA_OWNER`, `PRODUCT_TIER` on the table; `PII` on `PHONE`/`ADDRESS`/`CUSTOMER_NAME`); drop the `ADD ROW ACCESS POLICY` and the masking-fallback step. `V1.0.4__product_view.sql`: `CUSTOMER_DB.PRODUCT.CUSTOMER_PROFILE` secure view wraps `PHONE`, `ADDRESS` (`CONTACT`) and `CUSTOMER_NAME` (`IDENTIFIER`) in `PLATFORM_DB.GOVERNANCE.MASK_PII_STRING(col,'CUSTOMER')` and filters `WHERE PLATFORM_DB.GOVERNANCE.REGION_ALLOWED(REGION_NAME)`. Smoke expectations unchanged (Customer sees 5 regions unmasked; Marketing sees EUROPE/AMERICA, masked). **Add** `test_pii_tag_coverage`: every column in `CUSTOMER_DB.CURATED.MART_CUSTOMER_PROFILE` whose `PII` tag ≠ `NONE` (from `INFORMATION_SCHEMA.TAG_REFERENCES_ALL_COLUMNS`) appears wrapped in `MASK_PII_STRING` in `GET_DDL('VIEW','CUSTOMER_DB.PRODUCT.CUSTOMER_PROFILE')`. Note `CUSTOMER_NAME` masking is a spec-level addition: confirm it with the contract (Task 9).
- **Task 10 (DMFs):** DMFs are unavailable on Standard. Needs its own adaptation (contract-driven SQL checks writing a results table) — decide when Task 10 starts; not part of this plan.
