# ADR 0001 — IaC split and Terraform state

Status: accepted (2026-11-28)

## Decision
- **Terraform** owns platform objects (roles, grants, DBs, schemas, warehouses, tags, policies).
  **schemachange** owns data objects (tables, streams, tasks, views, DMFs) — added in Task 4.
- **State is local**, apply runs from the laptop as `SVC_DEPLOYER` (key-pair). CI runs only
  `fmt -check`, `validate` and the secrets guard.

## Why
- Sandbox with one operator and a 2-day time-box; HCP Terraform signup + tokens add setup with no demo value.
- Repo is public, so state (which can hold sensitive values) must not be committed or stored as a CI artifact.
- Plan/apply in CI needs remote state; with local state it would plan against an empty state.

## Trade-offs
- No PR plan output and no CI-driven apply; no state locking or history.
- Moving to HCP Terraform later = add a `cloud {}` block, `terraform init -migrate-state`, add the
  token secret, re-enable `plan`/`apply` in the workflows. This is the production pattern to describe.
