# ADR 0008 — Snowpipe auto-ingest for Sales shipment events (mechanics test)

Status: accepted (2026-11-29)

## Context
ADR 0007 exposes order events through an external table (data stays in S3) and lists Snowpipe as the alternative for hot, governed data.
To compare the two paths on real behaviour, Sales gets a second JSON dataset, shipment events, ingested with Snowpipe.
Scope is deliberately small: mechanics only, no stream/task/PRODUCT view/contract.

## Decision
- Prefix `sales/shipments/dt=YYYY-MM-DD/*.json` in the same bucket; `SALES_S3_INT` and the IAM read policy cover both prefixes.
- `SALES_DB.RAW.SHIPMENTS_STAGE` -> `PIPE SHIPMENTS_PIPE (AUTO_INGEST)` -> native table `SHIPMENTS_LANDING (VALUE VARIANT, FILE_NAME, FILE_ROW_NUMBER, LOADED_AT)`.
- The pipe has its own Snowflake-owned SQS queue. S3 allows one notification resource per bucket, so it holds two queues with disjoint
  prefixes (`sales/order_events/` -> external table, `sales/shipments/` -> pipe). A pipe on the order-events prefix was rejected: overlapping
  notifications conflict and the same events would be loaded twice.
- `SALES_ENGINEER` creates the pipe (`CREATE PIPE` added to the Sales RW roles); Snowpipe runs on serverless compute, no warehouse.

## Observed behaviour
| | Snowpipe (shipments) | External table (order events, ADR 0007) |
|---|---|---|
| Latency, S3 put -> rows queryable (n=5) | median **34 s** (15-47 s) | median ~78 s (75-86 s) |
| Data | copied into a native table | stays in S3 |
| Re-upload of the identical file | not loaded again (load metadata) | n/a (file list) |
| Stray `_SUCCESS` file under the prefix | ignored (`PATTERN = '.*[.]json'`) | ignored (same pattern) |
| Event with a missing field | lands as VARIANT, field reads NULL | same |
| Cost model | serverless per-file ingest credits + storage | query compute, no storage |
| Downstream | streams, time travel, masking policies possible | view-level controls only |

Measured with `scripts/measure_pipe_latency.py` (200 events per file, 2 s polling). Tiny files, so it shows direction, not scale.

## Consequences / limits
- Pipe load metadata (duplicate protection) is kept for 14 days; a file re-uploaded later with the same name can load again.
- If `TF_VAR_snowflake_pipe_sqs_arn` is unset on `terraform/aws` apply, the pipe notification is removed and ingestion silently stops
  (rows still arrive via `ALTER PIPE ... REFRESH` for files from the last 7 days).
- Recreating the pipe (`CREATE OR REPLACE`, e.g. a migration change) issues a new SQS ARN: update the env var and re-apply.
- Not built: stream + task into CURATED, PRODUCT view, contract, Marketing consumer (the ADR 0007 extension).
