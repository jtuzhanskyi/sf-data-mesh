# Snowflake Data Mesh Sandbox — Design

Date: 2026-11-28
Status: Approved; implemented (Tasks 1–11 complete; Task 12 observability/roadmap is optional and not built). S3 ingestion, deferred here, is implemented by `2026-11-29-s3-order-events-design.md`. Deviations for Standard edition: ADR 0003, 0005.

## 1. Intent

A learning sandbox to build hands-on, defensible experience for a customer interview on
Snowflake platform enablement & governance, data mesh, Terraform/IaC, and data sharing.
Every component should be something the owner built, deployed through CI, and can explain
("why this way, what are the trade-offs").

Interview questions it must support (AI and S3 deferred, see Non-goals):

- Q1/Q3 — data mesh implementation in Snowflake + Terraform experience
- Q2 — how data products, layers, and access were handled
- Q4 (sharing part) — sharing data between domains
- Q7 — roadmap / rollout approach

## 2. Goals

1. One Snowflake trial account hosting a small data mesh: two producer domains, one consumer domain.
2. Two data products built from `SNOWFLAKE_SAMPLE_DATA` (TPC-H), each in its own database.
3. Layered design inside each domain: RAW → CURATED → PRODUCT.
4. Transformations implemented with Snowflake Tasks (task graph) + one Stream-triggered task.
5. Governance: tag taxonomy, tag-based masking, a row access policy, RBAC hierarchy.
6. Data contracts (YAML in repo) driving Data Metric Functions (DMFs) and CI validation.
7. Cross-domain consumption via secure views/grants, and an internal (organization) listing.
8. All infrastructure and data objects deployed from GitHub via GitHub Actions.
9. Phased, step-by-step build, each phase executable as one Claude Code iteration.

## 3. Non-goals (deferred)

- S3 ingestion (storage integration, external stage/tables, Snowpipe, VARIANT JSON) — later phase.
- AI: Cortex, semantic views, Cortex Analyst / Snowflake Intelligence, AI monitoring — later phase.
- dbt, Dynamic Tables as the main transform engine (Dynamic Tables may be mentioned as a
  comparison in ADRs only).
- Multi-environment (dev/prod) promotion — single environment, but naming leaves room for it.

## 4. Anti-goals

- ClickOps: any object created by hand in Snowsight that is not in the repo.
- Using ACCOUNTADMIN for day-to-day deployment.
- A "mesh" that is really one shared database with schemas — domains must own separate databases,
  warehouses and roles.
- Over-engineering beyond what can be explained in an interview.

## 5. Constraints

- Snowflake **trial** account (Enterprise edition expected — verify in Phase 0).
- Trial may not allow creating a second account in the organization. Organization listings need a
  consumer account in the same org; if unavailable, the listing is demonstrated provider-side and
  cross-domain sharing is shown in-account.
- No AWS dependency for now → Terraform state on HCP Terraform free tier (default) instead of S3.
- Trial credits are limited → XS warehouses, auto-suspend 60s, resource monitors, tasks on modest
  schedules (and suspended when not demoing).

## 6. Approaches considered (deployment split)

| | Approach | Trade-off |
|---|---|---|
| **A (chosen)** | Terraform for platform objects (roles, grants, warehouses, DBs, schemas, tags, policies, resource monitors); versioned SQL migrations (schemachange) for data objects (tables, streams, tasks, views, DMF attachments) | Mirrors common enterprise practice; clean separation of platform vs. domain-owned code; two tools to run |
| B | Terraform for everything incl. tables/tasks | One tool, but table/task SQL changes cause drift and noisy diffs; poor fit for transformation logic |
| C | A + dbt for transforms | Industry-common, but adds a tool and the owner asked for Tasks |

Chosen: **A**, approved 2026-11-28.

## 7. Architecture

![Architecture](../../architecture/architecture.png)

Editable source: `docs/architecture/architecture.excalidraw`.

```
GitHub repo ──► GitHub Actions
                  PR:    terraform fmt/validate/plan, contract lint, SQL lint
                  merge: terraform apply → schemachange deploy → contract check
                     │  auth: key-pair service user SVC_DEPLOYER (no password)
                     ▼
Snowflake trial account
├─ PLATFORM_DB      GOVERNANCE (tags, masking/row policies), CONTRACTS (registry), MONITORING (DMF/quality views)
├─ SALES_DB         RAW → CURATED → PRODUCT        (producer domain)
├─ CUSTOMER_DB      RAW → CURATED → PRODUCT        (producer domain)
├─ MARKETING_DB     WORK / REPORTING                 (consumer domain)
├─ Warehouses       WH_PLATFORM, WH_SALES, WH_CUSTOMER, WH_MARKETING (XS) + resource monitors
└─ Organization listing for one or both products
```

### 7.1 Domains and data products

| Domain | Source (TPC-H, `SNOWFLAKE_SAMPLE_DATA.TPCH_SF1`) | Product (PRODUCT schema, secure views) |
|---|---|---|
| Sales | ORDERS, LINEITEM | `SALES_DAILY_REVENUE` (by date, nation/region key, order priority) |
| Customer | CUSTOMER, NATION, REGION | `CUSTOMER_PROFILE` (customer, segment, nation/region; phone/address PII masked) |
| Marketing (consumer) | both products | e.g. `REVENUE_BY_SEGMENT` view joining the two products |

### 7.2 Layers

- **RAW** — copy of source as landed, append-only, with `_LOADED_AT`, `_BATCH_ID`. A scheduled task
  simulates incremental loads (slices of ORDERS by date) so tasks/streams have something to process.
- **CURATED** — typed, deduplicated, conformed names, business keys; domain-internal only.
- **PRODUCT** — the public contract surface: aggregated / shaped tables, exposed **only** via
  secure views. Only PRODUCT is granted outside the domain.

### 7.3 Transformations

- Per domain, a task graph: root task (schedule) → `LOAD_RAW` → `BUILD_CURATED` → `BUILD_PRODUCT`
  → finalizer task that records run metadata.
- One stream on a RAW table + a task with `WHEN SYSTEM$STREAM_HAS_DATA(...)` to show change-driven
  processing (MERGE into CURATED).
- Tasks owned by the domain's engineer role, run on the domain warehouse; EXECUTE TASK granted to
  that role (not ACCOUNTADMIN).

### 7.4 Access model (RBAC)

- System: `ACCOUNTADMIN` (break-glass only), `SECURITYADMIN`/`USERADMIN` for role mgmt,
  `SYSADMIN` at the top of the custom hierarchy.
- Platform: `PLATFORM_ADMIN` (deployer service user), `GOVERNANCE_ADMIN` (owns tags/policies).
- Per domain, **functional roles**: `<D>_OWNER`, `<D>_ENGINEER`, `<D>_CONSUMER`.
- Per database, **access roles** (database roles): `<D>_RAW_RW`, `<D>_CURATED_RW`, `<D>_PRODUCT_R` etc.,
  granted to functional roles. Future grants on schemas.
- Cross-domain: `MARKETING_ENGINEER` receives `SALES_PRODUCT_R` and `CUSTOMER_PRODUCT_R` only.
- Demo users: one human-like user per functional role for showing what each persona sees.

### 7.5 Governance

- Tags in `PLATFORM_DB.GOVERNANCE`: `DOMAIN`, `DATA_OWNER`, `PII` (allowed values), `SENSITIVITY`,
  `PRODUCT_TIER`.
- Tag-based masking policies attached to the `PII` tag (string/number variants); unmasked for
  `<D>_OWNER`, masked for consumers.
- Row access policy on `CUSTOMER_PROFILE` using a mapping table (role → allowed regions).
- Governance objects owned by `GOVERNANCE_ADMIN` (central platform), applied by domains → the
  "federated computational governance" talking point.

### 7.6 Data contracts & quality

- `contracts/<domain>/<product>.yaml`: product name, owner, domain, version, description, schema
  (columns, types, nullable, PII flags, tags), SLA (freshness), quality rules, consumers.
- A small Python tool (`tools/contracts`) that:
  1. lints contracts (JSON-schema),
  2. generates SQL for tags and DMF attachments from the contract,
  3. validates the deployed object's columns/types against the contract (CI gate).
- DMFs: system (`NULL_COUNT`, `DUPLICATE_COUNT`, `FRESHNESS`, `ROW_COUNT`) + one custom DMF
  (e.g. negative revenue count), scheduled via `DATA_METRIC_SCHEDULE`.
- `PLATFORM_DB.MONITORING.DATA_QUALITY` view over `SNOWFLAKE.LOCAL.DATA_QUALITY_MONITORING_RESULTS`.
- Contract stored also as a registry row in `PLATFORM_DB.CONTRACTS` for discoverability.

### 7.7 Sharing / publishing

- In-account: grants of PRODUCT database roles to the consumer domain (primary demo path).
- Organization listing (internal marketplace) for `SALES_DAILY_REVENUE` with description, contract
  link, sample queries, request-access approval flow — **if** the trial supports org listings and a
  second account; otherwise documented and built provider-side only.

### 7.8 Repository layout (proposed)

```
.github/workflows/      ci.yml (PR), deploy.yml (main)
terraform/
  modules/domain/       DB, schemas, warehouse, monitor, roles, database roles, grants
  modules/governance/   tags, masking & row access policies
  envs/sandbox/         root module: platform + domain instances
migrations/
  platform/             V__ scripts for PLATFORM_DB objects
  sales/ customer/ marketing/   V__/R__ scripts: tables, streams, tasks, views, DMFs
contracts/<domain>/<product>.yaml
tools/contracts/        Python contract linter / generator / validator
docs/adr/               ADRs (IaC split, layering, RBAC, tasks vs dynamic tables, sharing)
docs/roadmap.md         rollout narrative for Q7
```

## 8. Phased plan (one Claude Code iteration each)

0. **Prereqs** — git repo + GitHub remote, verify trial edition / ORGADMIN / account creation,
   `SVC_DEPLOYER` user with key-pair, HCP Terraform workspace, GitHub secrets.
1. **Terraform foundation + CI** — provider, platform roles, warehouses, resource monitors,
   PR/merge workflows.
2. **Domain module** — reusable module; instantiate Sales, Customer, Marketing.
3. **Governance** — tags, masking policies, row access policy, demo users.
4. **RAW ingestion** — RAW tables, incremental-load simulation task (schemachange wired into CI).
5. **Transformations** — task graphs + stream task → CURATED, PRODUCT, secure views.
6. **Contracts & quality** — YAML contracts, Python tool, DMFs, quality view, CI gate.
7. **Publishing** — consumer access, Marketing view, organization listing.
8. **Observability & narrative** — ACCESS_HISTORY / lineage queries, ADRs, roadmap.
   Later: S3 ingestion, AI/Cortex.

### 8.1 Time-box: interview on 2026-11-30 (2 days)

| Priority | Phases | Depth |
|---|---|---|
| Must (day 1) | 0, 1, 2, 3 | Full: bootstrap, Terraform + CI, domain module, tags/masking/row policy |
| Must (day 2 AM) | 4, 5 | Full for Sales; Customer reuses the same pattern (smaller) |
| Must (day 2 PM) | 6, 7 (in-account) | Contracts + DMFs for 1 product; contract tool = lint + validate only (generation optional) |
| Nice | 7 (org listing) | Provider-side attempt; documented if trial blocks it |
| Nice | 8 | ADRs as short bullet notes + roadmap one-pager, written alongside each phase |

Every phase ends in a working, demo-able state so the build can stop at any point.

## 9. Decided by the owner

- Approach A (Terraform + schemachange) — 2026-11-28.
- Transformations with Tasks; layered design included.
- Tags, DMFs, data contracts included.
- S3 and AI deferred.
- Snowflake trial account (newly registered).

## 10. Calls made by the designer (open to correction)

- TPC-H from `SNOWFLAKE_SAMPLE_DATA` instead of a Marketplace install (already in every account).
- Domains: Sales, Customer (producers), Marketing (consumer).
- HCP Terraform free tier for state.
- Snowflake Terraform provider `snowflakedb/snowflake` (v2.x), key-pair auth.
- Contract format: custom lightweight YAML (inspired by the Open Data Contract Standard), not a full ODCS implementation.
- Single environment.

### 10.1 Deployment identity & ownership (designer's calls)

- **Bootstrap (one-time, ACCOUNTADMIN, scripted):** `bootstrap/bootstrap.sql` committed in repo and run
  once by hand. Creates `PLATFORM_ADMIN`, `GOVERNANCE_ADMIN`, `SVC_DEPLOYER` (key-pair, TYPE=SERVICE),
  and grants account-level privileges that need ACCOUNTADMIN: `CREATE DATABASE`, `CREATE WAREHOUSE`,
  `EXECUTE TASK`, `EXECUTE MANAGED TASK`, `EXECUTE DATA METRIC FUNCTION`, `APPLY TAG`,
  `APPLY MASKING POLICY`, `APPLY ROW ACCESS POLICY`, `CREATE ROLE`/`MANAGE GRANTS` (via SECURITYADMIN
  granted to SVC_DEPLOYER), `CREATE ORGANIZATION LISTING` / `CREATE SHARE` when needed.
  Resource monitors (ACCOUNTADMIN-only) are created in bootstrap too. This is the only ClickOps
  exception and it is versioned.
- **CI uses one service user** (`SVC_DEPLOYER`) with multiple granted roles; Terraform uses provider
  aliases per role (`SECURITYADMIN` for roles/grants, `SYSADMIN`-tree `PLATFORM_ADMIN` for
  DBs/warehouses, `GOVERNANCE_ADMIN` for tags/policies). A per-domain user is noted in ADRs as the
  production pattern.
- **schemachange runs once per domain** (workflow matrix), using the domain's `<D>_ENGINEER` role so
  domain objects (tables, streams, tasks, views) are owned by the domain. Separate change-history
  table per domain. Terraform always runs before schemachange.
- **Contract-generated SQL** (tags, DMF attachments) is generated by the tool and **committed** as
  repeatable (`R__`) migrations; CI fails if regenerated output differs from what is committed.
- **Terraform executes in GitHub Actions**; HCP Terraform is used **only for state** (local execution
  mode). Plan output is posted to the PR; secrets live only in GitHub.
- **Preview provider resources are allowed** (`preview_features_enabled`) where needed. Objects with
  no provider resource (DMF schedules, organization listing) go to schemachange/SQL.
- **Edition:** governance features require Enterprise. Phase 0 verifies; if the trial is Standard,
  re-register a trial as Enterprise (or Business Critical) rather than reduce scope.

## 11. Left to the builder

- Exact column lists of products, task schedules, DMF schedules.
- Exact naming of database roles beyond the convention above.
- Python tooling details (library choice for Snowflake connection, JSON-schema).
