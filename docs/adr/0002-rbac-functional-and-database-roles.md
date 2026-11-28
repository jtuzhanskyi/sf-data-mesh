# ADR 0002 — RBAC: functional roles + database roles

Status: accepted (2026-11-28)

- **Functional roles** per domain (`<D>_OWNER` > `<D>_ENGINEER` > `<D>_CONSUMER`) model *who you are*; the chain hangs under `PLATFORM_ADMIN` so the platform team can always intervene.
- **Database roles** (`RAW_RW`, `CURATED_RW`, `PRODUCT_RW`, `PRODUCT_R`) model *what you can touch*. They live inside the domain DB, so they move with it (clone, share, rename) and keep account-level role sprawl low.
- Privileges are granted to database roles only; functional roles just collect them. Adding a layer = one database role, no changes to users.
- **`PRODUCT_R` is the only grant that crosses a domain boundary** (`sharing.tf`). Consumers get USAGE on DB + PRODUCT schema + SELECT on (future) views, nothing in RAW/CURATED — enforced by a smoke test.
- `PRODUCT` holds only secure views, so `PRODUCT_RW` gets just CREATE VIEW (not tables); backing tables live in CURATED.
- Future grants need MANAGE GRANTS, so those resources use the `SECURITYADMIN` provider alias; objects stay owned by `PLATFORM_ADMIN`.
- Production variant: per-domain service users instead of one `SVC_DEPLOYER` holding every `<D>_ENGINEER`.
