# ADR 0002 — RBAC: functional roles + database roles

Status: accepted (2026-11-28)

- **Functional roles** per domain (`<D>_OWNER` > `<D>_ENGINEER` > `<D>_CONSUMER`) model *who you are*; the chain hangs under `PLATFORM_ADMIN` so the platform team can always intervene.
- **Database roles** (`RAW_RW`, `CURATED_RW`, `PRODUCT_RW`, `PRODUCT_R`) model *what you can touch*. They live inside the domain DB, so they move with it (clone, share, rename) and keep account-level role sprawl low.
- Data privileges are granted to database roles; functional roles collect them. Warehouse, change-history schema and capability roles are granted directly to the functional role. Names are DB-scoped (`RAW_RW`, not `SALES_RAW_RW`) because the database already qualifies them. Adding a layer = one database role, no changes to users.
- **`PRODUCT_R` is the only grant that crosses a domain boundary** (`sharing.tf`). Consumers get USAGE on DB + PRODUCT schema + SELECT on (future) views, nothing in RAW/CURATED — enforced by a smoke test.
- `PRODUCT` holds only secure views, so `PRODUCT_RW` gets just CREATE VIEW (not tables); backing tables live in CURATED.
- Future grants need MANAGE GRANTS, so those resources use the `SECURITYADMIN` provider alias; databases, schemas and warehouses are owned by `PLATFORM_ADMIN`; tables, views, streams and tasks are owned by `<D>_ENGINEER` (created by migrations).
- Production variant: per-domain service users instead of one `SVC_DEPLOYER` holding every `<D>_ENGINEER`.
- Marketing gets only `TASK_OPERATOR` (no `SAMPLE_READER`): otherwise it could read raw TPC-H and bypass Customer masking/row policies. All consumers get warehouse USAGE; Marketing's consumer reads `REPORTING` via `REPORTING_R`.
- The sample-data share grants USAGE to `PUBLIC`; `bootstrap/02_revoke_public_sample.sql` (ACCOUNTADMIN, run once) revokes it so only `SAMPLE_READER` can read raw TPC-H. Marketing therefore reaches data only via `PRODUCT_R` (smoke-tested).
