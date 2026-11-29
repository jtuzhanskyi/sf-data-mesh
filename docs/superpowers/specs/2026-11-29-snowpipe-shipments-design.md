# Snowpipe mechanics test: Sales shipment events (short design)

Status: approved by the user in chat, 2026-11-29 ("just to check mechanics of snowpipe", dataset belongs to Sales).

## Intent
Exercise Snowpipe auto-ingest end to end on a second Sales dataset in the existing S3 bucket, and measure its latency against the
external-table path (ADR 0007: ~80 s).

## Goals
- New JSON dataset `sales/shipments/dt=YYYY-MM-DD/*.json` (generator + upload script, same style as order events).
- `SALES_DB.RAW`: stage on `SALES_S3_INT`, native table `SHIPMENTS_LANDING` (VARIANT `VALUE`, `FILE_NAME`, `LOADED_AT`), `PIPE SHIPMENTS_PIPE` (AUTO_INGEST).
- AWS: second S3 -> SQS notification (pipe's queue) filtered on `sales/shipments/`; integration allowed locations and IAM read policy extended.
- Smoke test (upload, poll until rows appear), latency measurement, ADR 0008, runbook section.

## Non-goals / anti-goals
- No stream, task, PRODUCT view, contract, or Marketing consumer (that is the ADR 0007 "Snowpipe extension", a separate step).
- Must not disturb the existing order-events external table or its notification.

## Approaches
1. **Separate prefix + separate SQS notification (chosen).** Clean, no overlap with the external table's notification.
2. Pipe on the `order_events` prefix: rejected, overlapping S3 notifications conflict and the data would be double-counted.

## Constraints
Public repo (no bucket name/ARNs committed; `{{ s3_bucket }}` templating as in V1.3.0). Standard edition. `terraform apply` on both roots
and the AWS profile `sf-mesh` are needed; confirm with the user before applying.

## Left to the builder
Event schema details, file naming, polling interval/timeouts, test layout.
